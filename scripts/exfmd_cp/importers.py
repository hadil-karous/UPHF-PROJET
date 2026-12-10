"""Archive completed simulator recordings without calling any simulators."""
import csv
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from .storage import FINALIZED, Recorder, digest, json_lines, read_json, safe_id, write_json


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


def recording_source(source):
    source = Path(source).resolve()
    if not source.is_dir():
        raise ValueError(f"Recording directory not found: {source}")
    return source


def archive_run(source, recorder, observer_id, include_ros):
    candidates = {p for pattern in ("*.json", "*.jsonl", "*.csv", "*.yaml", "*.yml", "*.ini", "*.sumocfg", "*.xml", "*.log")
                  for p in source.glob(pattern) if p.is_file()}
    for name in ("fusion", "joined-perceptions", "cpm-tx", "f2md-events", "output", "omnet-results"):
        candidates.update(p for p in (source / name).rglob("*")
                          if p.is_file() and (p.suffix in (".json", ".jsonl", ".sca", ".vec", ".vci")
                                              or p.name.startswith("log_vehicle_")))
    original = recorder.path / "original"
    source_hashes = {}
    for path in sorted(candidates):
        relative = path.relative_to(source)
        destination = original / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        source_hashes[relative.as_posix()] = digest(destination)
    # Parse only immutable archived copies.
    if include_ros:
        has_ros = False
        for line_number, event in enumerate(json_lines(original / "ros-messages.jsonl"), 1):
            topic = event.get("topic", "")
            location = f"original/ros-messages.jsonl:{line_number}"
            if topic.endswith("/perceived_objects"):
                has_ros = True
                message = event.get("message", {})
                payload = json.loads(message["data"]) if isinstance(message.get("data"), str) else message
                recorder.append("perception", payload, observer_id=observer_from_topic(topic),
                                source=location, acquisition_monotonic_s=event.get("wall_monotonic"))
            elif topic.endswith("/cpm"):
                recorder.append("cpm", event, source=location,
                                acquisition_monotonic_s=event.get("wall_monotonic"))
        if not has_ros:
            fusion = sorted((original / "fusion").glob("*.json"))
            paths = fusion or sorted((original / "joined-perceptions").glob("*.json"))
            values = [(p, read_json(p)) for p in paths]
            values.sort(key=lambda pair: pair[1].get("frame_id", -1))
            for path, payload in values:
                recorder.append("perception", payload, observer_id=observer_id,
                                source=path.relative_to(recorder.path).as_posix())
    for path in sorted(original.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(original)
        provenance = "original/" + rel.as_posix()
        if "f2md-events" in rel.parts or path.name.startswith(("alert_", "logjson_cpm_report_")):
            events = json_lines(path) if path.suffix == ".jsonl" else [native_json(path, provenance)]
            for value in events:
                recorder.append("f2md", value, source=provenance)
        elif "cpm-tx" in rel.parts or path.name.startswith("logjson_cpm_"):
            recorder.append("cpm", native_json(path, provenance), source=provenance)
        elif path.name in ("visual-states.jsonl", "frame-times.jsonl"):
            for value in json_lines(path):
                recorder.append("reference", value, source=provenance)
        elif path.name == "positions.csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for number, row in enumerate(csv.DictReader(stream), 2):
                    recorder.append("reference", row, source=f"{provenance}:{number}")
    return source_hashes


def import_run(source, root, run_id, observer_id="/carla/hero", metadata=None):
    """Prefer ROS perception callbacks and retain other copies as raw evidence."""
    source = recording_source(source)
    meta = {"source_recording": str(source), "acquisition": "offline_import",
            "observer_namespace": observer_id, "weather": None, "traffic_density": None,
            "sensor_configuration": None, "simulation_configuration": None,
            "coordinate_convention": "per-payload only; undeclared legacy frames remain unknown",
            "station_id_mapping": {}, "annotation_policy": "independent verified evidence only",
            **(metadata or {})}
    with Recorder(root, run_id, meta) as recorder:
        source_hashes = archive_run(source, recorder, observer_id, include_ros=True)
        write_json(Path(root) / "metadata" / f"{run_id}.sources.json", source_hashes)
    return recorder.counts


def finalize_run(source, root, run_id):
    """Publish finalized simulator files alongside a closed passive capture."""
    source = recording_source(source)
    root = Path(root).resolve()
    run_id = safe_id(run_id)
    run = root / "raw" / run_id
    metadata = root / "metadata" / f"{run_id}.json"
    capture_manifest = root / "metadata" / f"{run_id}.manifest.json"
    if not (run.is_dir() and metadata.is_file() and capture_manifest.is_file()
            and read_json(metadata).get("capture_complete") is True):
        raise ValueError(f"Finalization requires a cleanly closed capture: {run_id}")
    target = run / FINALIZED
    if target.exists():
        raise ValueError(f"Simulator archive already finalized: {run_id}")
    with TemporaryDirectory(dir=root, prefix=".finalize-") as staging:
        with Recorder(staging, run_id, segment=FINALIZED) as recorder:
            archive_run(source, recorder, None, include_ros=False)
        files = read_json(Path(staging) / "metadata" / capture_manifest.name)
        write_json(recorder.path / "manifest.json", {"run_id": run_id, "source": str(source),
                   "capture_counts": recorder.counts, "files": files})
        recorder.path.rename(target)
    return recorder.counts
