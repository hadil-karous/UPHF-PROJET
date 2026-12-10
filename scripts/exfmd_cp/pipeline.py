"""One canonical observation stream feeds CSV, graphs, sequences and annotations."""
import collections
import csv
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import quote

from .schema import (CATEGORICAL, CLOCKS, EDGE_FEATURES, NODE_FEATURES, NUMERIC,
                     TABLE_COLUMNS, schema)
from .storage import FINALIZED, channel_events, json_lines, read_json, write_json


def number(value):
    return value if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) else None


def identifier(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip():
        return None
    return str(value)


def scoped(*parts):
    return "/".join(quote(str(p), safe="") for p in parts)


def dump_lines(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, allow_nan=False, ensure_ascii=False) + "\n")


def canonical_events(root):
    for path in sorted((Path(root) / "raw").glob("*/perception.jsonl")):
        yield from json_lines(path)


def tracked_world(root, event, meta, payload, frame_id):
    original = event["payload"]
    if "tracked_world" in original:
        return original["tracked_world"]
    # A single observer and an exact archived contract identify the same
    # measurement. Keep source actor IDs and world kinematics out of features.
    topics = meta.get("topics", [])
    if len(topics) == 1 and list(topics[0]) == [event["source"], event["observer_id"]] and frame_id and frame_id.isdecimal():
        trace = Path(root) / "raw" / event["run_id"] / FINALIZED / "original" / "fusion" / f"frame-{frame_id}.json"
        if trace.is_file():
            evidence = read_json(trace)
            if evidence.get("contract") == payload:
                return evidence.get("tracked_world", [])
    return []


def normalize(root):
    rows, frames, issues = [], [], []
    history = {}
    last_times = {}
    last_hits = {}
    epochs = collections.defaultdict(int)
    run_metadata = {}
    for event in canonical_events(root):
        run = event["run_id"]
        if run not in run_metadata:
            run_metadata[run] = read_json(Path(root) / "metadata" / f"{run}.json")
        meta = run_metadata[run]
        original = event["payload"]
        payload = original.get("contract", original)
        observer = identifier(event.get("observer_id"))
        stamp = number(payload.get("measurement_time_s"))
        clock = payload.get("time_base")
        if clock not in CLOCKS or stamp is None or stamp < 0:
            if stamp is not None or clock is not None:
                issues.append({"kind": "invalid_simulation_timestamp", "record_id": event["record_id"]})
            stamp, clock = None, None
        frame_id = identifier(payload.get("frame_id"))
        frame = {"record_id": event["record_id"], "run_id": run, "observer_id": observer,
                 "timestamp": stamp, "time_base": clock, "frame_id": frame_id,
                 "sequence_index": len(frames), "acquisition_monotonic_s": event.get("acquisition_monotonic_s"),
                 "reference_origin": payload.get("reference"), "observation_ids": []}
        frames.append(frame)
        time_key = (run, observer, clock)
        if stamp is not None:
            if time_key in last_times and stamp < last_times[time_key]:
                issues.append({"kind": "nonmonotonic_timestamp", "record_id": event["record_id"]})
            last_times[time_key] = stamp
        if observer is None:
            issues.append({"kind": "invalid_observer_id", "record_id": event["record_id"]})
        objects = payload.get("objects", [])
        if not isinstance(objects, list):
            issues.append({"kind": "invalid_objects", "record_id": event["record_id"]})
            objects = []
        if "count" in payload and payload["count"] != len(objects):
            issues.append({"kind": "object_count_mismatch", "record_id": event["record_id"]})
        # Fusion world diagnostics supplement score/range ONLY via an exact local
        # tracker join. World positions and simulator IDs never enter features.
        world = collections.defaultdict(list)
        for item in tracked_world(root, event, meta, payload, frame_id):
            world[identifier(item.get("track_id"))].append(item)
        for index, obj in enumerate(objects):
            if not isinstance(obj, dict):
                raise ValueError(f"Object is not a mapping: {event['record_id']}:{index}")
            oid = f"{event['record_id']}:{index:05d}"
            local_id = identifier(obj.get("track_id", obj.get("object_id")))
            if local_id is None:
                issues.append({"kind": "invalid_object_id", "observation_id": oid})
            track_base = (run, observer, local_id)
            hits = number(obj.get("hits"))
            if local_id is not None and hits is not None:
                if track_base in last_hits and hits < last_hits[track_base]:
                    epochs[track_base] += 1
                    issues.append({"kind": "tracker_reset", "observation_id": oid})
                last_hits[track_base] = hits
            track = scoped(run, observer, payload.get("tracker_epoch", epochs[track_base]), local_id) if observer is not None and local_id is not None else None
            row = dict.fromkeys(TABLE_COLUMNS)
            row.update(observation_id=oid, record_id=event["record_id"], run_id=run,
                       observer_id=observer, object_id=local_id, track_key=track,
                       timestamp=stamp, time_base=clock, frame_id=frame_id,
                       acquisition_monotonic_s=number(event.get("acquisition_monotonic_s")),
                       sequence_index=frame["sequence_index"], coordinate_frame=payload.get("frame"),
                       velocity_frame=payload.get("velocity_frame"), source=event.get("source"))
            for key in ("x", "y", "z", "vx", "vy", "distance", "score", "hits", "class_id", "acceleration"):
                row[key] = number(obj.get(key))
                if key in obj and obj[key] is not None and row[key] is None:
                    issues.append({"kind": "invalid_numeric_value", "feature": key, "observation_id": oid})
            row["heading"] = number(obj.get("heading_deg"))
            row["category"] = obj.get("class") if isinstance(obj.get("class"), str) else None
            row["sensor_type"] = obj.get("sensor_type", payload.get("sensor_type", meta.get("sensor_type")))
            row["sensor_range"] = number(obj.get("sensor_range_m", payload.get("sensor_range_m", meta.get("sensor_range_m"))))
            if row["score"] is None and len(world.get(local_id, [])) == 1:
                row["score"] = number(world[local_id][0].get("score"))
            row["speed"] = number(obj.get("speed", obj.get("velocity")))
            ground = row["velocity_frame"] == "ground_ENU" and payload.get("frame") == "ENU"
            if row["speed"] is None and ground and row["vx"] is not None and row["vy"] is not None:
                row["speed"] = math.hypot(row["vx"], row["vy"])
            if row["distance"] is None and payload.get("frame") == "ENU" and row["x"] is not None and row["y"] is not None:
                row["distance"] = math.hypot(row["x"], row["y"])
            row["velocity_status"] = "ground_declared" if ground else "frame_unverified"
            if hits is not None and hits <= 1:
                row["velocity_status"] = "tracker_initialization"
            row["acceleration_source"] = "native" if row["acceleration"] is not None else None
            hkey = (track, clock, row["velocity_frame"])
            previous = history.get(hkey)
            if (track and stamp is not None and ground and row["velocity_status"] == "ground_declared"
                    and row["speed"] is not None):
                if previous and row["acceleration"] is None:
                    dt = stamp - previous["timestamp"]
                    if 0 < dt <= 1.0:
                        row["acceleration"] = (row["speed"] - previous["speed"]) / dt
                        row["acceleration_source"] = "causal_speed_difference"
                if previous is None or stamp > previous["timestamp"]:
                    history[hkey] = row
            rows.append(row)
            frame["observation_ids"].append(oid)
    return rows, frames, issues


def make_graphs(rows, frames, metadata):
    by_id = {r["observation_id"]: r for r in rows}
    grouped = collections.defaultdict(list)
    for frame in frames:
        key = (frame["run_id"], frame["time_base"], frame["timestamp"])
        if frame["timestamp"] is None:
            key += (frame["record_id"],)
        grouped[key].append(frame)
    graphs = []
    counters = collections.Counter()
    for key, batch in grouped.items():
        run, clock, stamp = key[:3]
        graph = {"schema_version": 1, "graph_id": f"{run}:graph:{counters[run]:09d}", "run_id": run,
                 "timestamp": stamp, "time_base": clock,
                 "synchronization": "simulation_timestamp" if stamp is not None else "acquisition_only",
                 "record_ids": [f["record_id"] for f in batch], "frame_ids": [f["frame_id"] for f in batch],
                 "acquisition_monotonic_s": [f["acquisition_monotonic_s"] for f in batch],
                 "node_ids": [], "track_keys": [], "node_types": [], "node_categorical": [],
                 "node_coordinate_context": [], "x": [], "x_mask": [], "edge_index": [[], []],
                 "edge_attr": [], "edge_attr_mask": [], "edge_categorical": [], "edge_context": [],
                 "observation_ids": [], "annotation_refs": [], "reference_refs": [],
                 "x_columns": NODE_FEATURES, "edge_attr_columns": EDGE_FEATURES,
                 "metadata": {k: metadata[run].get(k) for k in ("weather", "traffic_density", "sensor_configuration", "simulation_configuration")},
                 "association_status": "observer_scoped_tracks; physical cross-observer association unresolved"}
        counters[run] += 1
        station_nodes = {}
        used_tracks = set()

        def add_node(node_id, track, kind, features, category, context):
            graph["node_ids"].append(node_id)
            graph["track_keys"].append(track)
            graph["node_types"].append(kind)
            graph["node_categorical"].append(category)
            graph["node_coordinate_context"].append(context)
            graph["x"].append(features)
            graph["x_mask"].append([v is not None for v in features])
            return len(graph["node_ids"]) - 1

        for frame in batch:
            observer = frame["observer_id"]
            station_key = observer if observer is not None else frame["record_id"]
            if station_key not in station_nodes:
                # Reference trajectories are deliberately not used for station x.
                station_nodes[station_key] = add_node(scoped(run, "station", station_key), None, "station",
                                                     [1] + [None] * (len(NODE_FEATURES) - 1), {}, None)
            for oid in frame["observation_ids"]:
                row = by_id[oid]
                track = row["track_key"]
                node_id = track or scoped(run, "unresolved", oid)
                # Repeated measurements of one track get state-instance nodes.
                # No conflict resolution, averaging, coalescing or edge removal.
                if node_id in used_tracks:
                    node_id += "/measurement/" + quote(oid, safe="")
                used_tracks.add(node_id)
                target = add_node(node_id, track, "observed_track", [0] + [row[k] for k in NODE_FEATURES[1:]],
                                  {k: row[k] for k in CATEGORICAL},
                                  {"frame": row["coordinate_frame"], "velocity_frame": row["velocity_frame"],
                                   "observer_id": observer, "origin": frame["reference_origin"]})
                graph["edge_index"][0].append(station_nodes[station_key])
                graph["edge_index"][1].append(target)
                values = [row[k] for k in EDGE_FEATURES]
                graph["edge_attr"].append(values)
                graph["edge_attr_mask"].append([v is not None for v in values])
                graph["edge_categorical"].append({k: row[k] for k in CATEGORICAL})
                graph["edge_context"].append({k: row[k] for k in (
                    "observer_id", "object_id", "record_id", "timestamp", "time_base",
                    "coordinate_frame", "velocity_frame", "velocity_status", "acceleration_source", "source")})
                graph["observation_ids"].append(oid)
                graph["annotation_refs"].append(oid)
                graph["reference_refs"].append([])
        graph["num_nodes"] = len(graph["node_ids"])
        graphs.append(graph)
    # Sorting is within run/clock; unknown-clock acquisition order is preserved.
    graphs.sort(key=lambda g: (g["run_id"], g["time_base"] or "", g["timestamp"] if g["timestamp"] is not None else -1))
    return graphs


def reference_index(root):
    records = []
    frame_lookup = collections.defaultdict(list)
    for run_dir in sorted((Path(root) / "raw").iterdir()):
        if not run_dir.is_dir():
            continue
        for event in channel_events(run_dir, "reference"):
            payload = event["payload"]
            records.append(event)
            fid = identifier(payload.get("frame_id", payload.get("carla_frame")))
            if fid is not None:
                frame_lookup[event["run_id"], fid].append(event["record_id"])
    return records, frame_lookup


def annotations(root, rows):
    """No automatic normal/malicious labels from predictions or sensor errors."""
    known = {row["observation_id"] for row in rows}
    approved = {}
    for entry in json_lines(Path(root) / "annotations" / "approved.jsonl"):
        oid = entry.get("observation_id")
        if oid not in known or oid in approved:
            raise ValueError(f"Unknown/duplicate annotation observation_id: {oid}")
        if (entry.get("source_kind") not in ("simulator_reference", "approved_research_recording")
                or entry.get("verified") is not True or not entry.get("evidence_ref")
                or not entry.get("validator") or not entry.get("label")
                or entry.get("status") not in ("verified_normal", "independently_validated")
                or (entry.get("status") == "verified_normal" and entry.get("label") != "normal")):
            raise ValueError(f"Independent annotation evidence required for {oid}")
        approved[oid] = entry
    return [{"observation_id": row["observation_id"], "run_id": row["run_id"],
             "status": "unknown", "label": None, "source_kind": None,
             "evidence_ref": None, **approved.get(row["observation_id"], {})} for row in rows]


def build(root):
    root = Path(root)
    metadata = {p.stem: read_json(p) for p in (root / "metadata").glob("*.json")
                if not any(p.name.endswith(s) for s in (".manifest.json", ".sources.json"))}
    rows, frames, issues = normalize(root)
    graphs = make_graphs(rows, frames, metadata)
    refs, ref_lookup = reference_index(root)
    reference_links = []
    for row in rows:
        links = ref_lookup.get((row["run_id"], row["frame_id"]), [])
        reference_links.append({"observation_id": row["observation_id"], "reference_record_ids": links,
                                "association": "same_frame_only; object_identity_unresolved" if links else "unresolved"})
    links_by_id = {r["observation_id"]: r["reference_record_ids"] for r in reference_links}
    for graph in graphs:
        graph["reference_refs"] = [links_by_id[oid] for oid in graph["observation_ids"]]
    dump_lines(root / "tabular" / "observations.jsonl", rows)
    with (root / "tabular" / "observations.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=TABLE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    dump_lines(root / "graphs" / "graphs.jsonl", graphs)
    dump_lines(root / "metadata" / "frames.jsonl", frames)
    dump_lines(root / "reference" / "records.jsonl", refs)
    dump_lines(root / "reference" / "observation_links.jsonl", reference_links)
    annotation_rows = annotations(root, rows)
    dump_lines(root / "annotations" / "observations.jsonl", annotation_rows)
    for status in ("verified_normal", "independently_validated", "unknown"):
        dump_lines(root / "annotations" / f"{status}.jsonl", [a for a in annotation_rows if a["status"] == status])
    dump_lines(root / "reports" / "normalization_issues.jsonl", issues)
    write_json(root / "metadata" / "schema.json", schema())
    # Ordered temporal manifests; future windows must stay within one run + clock.
    sequences = collections.defaultdict(list)
    for graph in graphs:
        sequences[graph["run_id"], graph["time_base"]].append(graph["graph_id"])
    dump_lines(root / "graphs" / "sequences.jsonl", [
        {"run_id": run, "time_base": clock, "graph_ids": ids, "temporal_ready": clock is not None}
        for (run, clock), ids in sequences.items()])
    tracks = collections.defaultdict(list)
    for row in rows:
        if row["track_key"]:
            tracks[row["run_id"], row["track_key"], row["time_base"]].append(row)
    dump_lines(root / "tabular" / "sequences.jsonl", [
        {"run_id": run, "track_key": track, "time_base": clock, "temporal_ready": clock is not None,
         "observation_ids": [r["observation_id"] for r in sorted(values, key=lambda r: (r["timestamp"] if r["timestamp"] is not None else r["sequence_index"]))]}
        for (run, track, clock), values in tracks.items()])
    return rows, graphs


def split_runs(root, assignment, persist=True):
    """Explicit independent-run allocation; reject recording copies across splits."""
    root = Path(root)
    runs = sorted(p.name for p in (root / "raw").iterdir() if p.is_dir())
    if set(assignment) != set(runs) or any(v not in ("train", "validation", "test") for v in assignment.values()):
        raise ValueError("Assign every run exactly once to train, validation or test")
    if len(runs) < 3 or set(assignment.values()) != {"train", "validation", "test"}:
        raise ValueError("At least three independent runs and three nonempty partitions are required")
    signatures = {}
    nonempty_splits = set()
    for run in runs:
        events = list(json_lines(root / "raw" / run / "perception.jsonl"))
        if any(e["payload"].get("contract", e["payload"]).get("objects") for e in events):
            nonempty_splits.add(assignment[run])
        # Ignores capture envelopes, paths, clock of acquisition and run name.
        canonical = json.dumps([e["payload"] for e in events], sort_keys=True, separators=(",", ":"))
        signature = hashlib.sha256(canonical.encode()).hexdigest()
        if signature in signatures and assignment[signatures[signature]] != assignment[run]:
            raise ValueError(f"Identical perception recording in different partitions: {run}, {signatures[signature]}")
        signatures[signature] = run
    if nonempty_splits != {"train", "validation", "test"}:
        raise ValueError("Each partition needs an independent run with perception observations; reference-only runs do not count")
    if persist:
        write_json(root / "metadata" / "partitions.json", {"strategy": "explicit_independent_runs", "runs": assignment})
