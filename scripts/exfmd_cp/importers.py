"""Read the repository's existing recordings without calling any simulators."""
import json
import shutil
from pathlib import Path

from .storage import Recorder, digest, json_lines, read_json, write_json


def observer_from_topic(topic):
    # A ROS role/namespace, NOT an inferred ITS station ID.
    return topic.rsplit("/perceived_objects", 1)[0] if topic.endswith("/perceived_objects") else None


def native_json(path, source):
    """Invalid native logs remain opaque evidence, never repaired measurements."""
    try:
        return read_json(path)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        return {"parse_status": "invalid_native_json", "raw_source": source,
                "parse_error": str(error)}


def import_run(source, root, run_id, observer_id="/carla/hero", metadata=None):
    """Prefer ROS perception callbacks; use Fusion traces only if ROS absent.

    Other copies of the same measurements stay in original/. They are not
    concatenated into a second, duplicate perception stream.
    """
    source = Path(source).resolve()
    if not source.is_dir():
        raise ValueError(f"Recording directory not found: {source}")
    candidates = {p for pattern in ("*.json", "*.jsonl", "*.csv", "*.yaml", "*.yml", "*.ini", "*.sumocfg", "*.xml", "*.log")
                  for p in source.glob(pattern) if p.is_file()}
    for name in ("fusion", "joined-perceptions", "cpm-tx", "f2md-events", "output"):
        candidates.update(p for p in (source / name).rglob("*")
                          if p.is_file() and p.suffix in (".json", ".jsonl"))
    ros_path = source / "ros-messages.jsonl"
    has_ros = any(e.get("topic", "").endswith("/perceived_objects") for e in json_lines(ros_path))
    meta = {"source_recording": str(source), "acquisition": "offline_import",
            "observer_namespace": observer_id, "weather": None, "traffic_density": None,
            "sensor_configuration": None, "simulation_configuration": None,
            "coordinate_convention": "per-payload only; undeclared legacy frames remain unknown",
            "station_id_mapping": {}, "annotation_policy": "independent verified evidence only",
            **(metadata or {})}
    with Recorder(root, run_id, meta) as recorder:
        original = recorder.path / "original"
        source_hashes = {}
        for path in sorted(candidates):
            relative = path.relative_to(source)
            destination = original / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            source_hashes[relative.as_posix()] = digest(destination)
        # Always parse the archived bytes, never a source file that might change.
        ros_path = original / "ros-messages.jsonl"
        for line_number, event in enumerate(json_lines(ros_path), 1):
            topic = event.get("topic", "")
            location = f"original/ros-messages.jsonl:{line_number}"
            if topic.endswith("/perceived_objects"):
                message = event.get("message", {})
                payload = json.loads(message["data"]) if isinstance(message.get("data"), str) else message
                recorder.append("perception", payload, observer_id=observer_from_topic(topic),
                                source=location, acquisition_monotonic_s=event.get("wall_monotonic"))
            elif topic.endswith("/cpm"):
                # ROS copies are explicitly not native radio receptions.
                recorder.append("cpm", event, source=location,
                                acquisition_monotonic_s=event.get("wall_monotonic"))
        if not has_ros:
            fusion = sorted((original / "fusion").glob("*.json"))
            paths = fusion or sorted((original / "joined-perceptions").glob("*.json"))
            # Native file names are lexical, not chronological (frame-100 vs frame-99).
            values = [(p, read_json(p)) for p in paths]
            values.sort(key=lambda pair: pair[1].get("frame_id", -1))
            for path, payload in values:
                recorder.append("perception", payload, observer_id=observer_id,
                                source=path.relative_to(recorder.path).as_posix())
        # Archive all native logs, decisions, evaluation statuses and trace sidecars.
        for path in sorted(original.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(original)
            if "cpm-tx" in rel.parts or path.name.startswith("logjson_cpm_"):
                recorder.append("cpm", native_json(path, "original/" + rel.as_posix()), source="original/" + rel.as_posix())
            elif "f2md-events" in rel.parts or path.name.startswith("alert_"):
                events = json_lines(path) if path.suffix == ".jsonl" else [native_json(path, "original/" + rel.as_posix())]
                for value in events:
                    recorder.append("f2md", value, source="original/" + rel.as_posix())
            elif path.name in ("visual-states.jsonl", "frame-times.jsonl"):
                for value in json_lines(path):
                    recorder.append("reference", value, source="original/" + rel.as_posix())
            elif path.name == "positions.csv":
                import csv
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    for number, row in enumerate(csv.DictReader(stream), 2):
                        recorder.append("reference", row, source=f"original/{rel.as_posix()}:{number}")
        write_json(Path(root) / "metadata" / f"{run_id}.sources.json", source_hashes)
    return recorder.counts
