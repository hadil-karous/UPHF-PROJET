"""Independent on-disk correspondence and integrity audit."""
import collections
import csv
from pathlib import Path

from .pipeline import annotations, identifier, normalize, number, reference_index, scoped, split_runs
from .schema import CATEGORICAL, DEFINITIONS, EDGE_FEATURES, NODE_FEATURES, NUMERIC, TABLE_COLUMNS
from .storage import CHANNELS, FINALIZED, channel_events, digest, json_lines, read_json, write_json


def check_manifest(directory, manifest, excluded, label, errors):
    actual = {p.relative_to(directory).as_posix(): p for p in directory.rglob("*")
              if p.is_file() and p.relative_to(directory).parts[0] != excluded}
    if set(manifest) != set(actual):
        errors.append(f"Raw manifest file set mismatch: {label}")
    for rel, path in actual.items():
        if rel in manifest and digest(path) != manifest[rel]:
            errors.append(f"Raw content checksum mismatch: {label}/{rel}")


def check_synchronization(frames, references, errors):
    tolerance = {"carla_simulation_seconds": 1e-6, "sumo_simulation_seconds": 1e-9}
    reference_times = {}
    for event in references:
        payload = event["payload"]
        frame_id = identifier(payload.get("frame_id", payload.get("carla_frame")))
        if frame_id is None:
            continue
        for field, clock in (("carla_time_s", "carla_simulation_seconds"),
                             ("sumo_time_s", "sumo_simulation_seconds"),
                             ("sumo_time", "sumo_simulation_seconds")):
            if field not in payload:
                continue
            value = payload[field]
            try:
                stamp = number(float(value) if isinstance(value, str) else value)
            except ValueError:
                stamp = None
            key = (event["run_id"], frame_id, clock)
            if stamp is None or stamp < 0:
                errors.append(f"Invalid reference timestamp for {key}: {event['record_id']}")
            elif key in reference_times and abs(reference_times[key] - stamp) > tolerance[clock]:
                errors.append(f"Conflicting reference timestamps for {key}: {event['record_id']}")
            else:
                reference_times.setdefault(key, stamp)

    frame_times, time_frames, matched = {}, {}, set()
    for frame in frames:
        run, fid, clock, stamp = (frame[k] for k in ("run_id", "frame_id", "time_base", "timestamp"))
        if clock is None or fid is None:
            continue
        key = (run, fid, clock)
        time_key = (run, stamp, clock)
        if frame_times.setdefault(key, stamp) != stamp:
            errors.append(f"Producer frame has inconsistent timestamps: {frame['record_id']}")
        if time_frames.setdefault(time_key, fid) != fid:
            errors.append(f"Producer timestamp has inconsistent frame identifiers: {frame['record_id']}")
        if key in reference_times:
            if abs(reference_times[key] - stamp) > tolerance[clock]:
                errors.append(f"Perception/reference timestamp mismatch: {frame['record_id']}")
            else:
                matched.add(frame["record_id"])
    return matched


def declared_origin(frame):
    origin = frame["reference_origin"]
    if not isinstance(origin, dict):
        return False
    lat, lon = number(origin.get("latitude")), number(origin.get("longitude"))
    return lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180


def validate(root):
    root = Path(root)
    rows = list(json_lines(root / "tabular" / "observations.jsonl"))
    graphs = list(json_lines(root / "graphs" / "graphs.jsonl"))
    errors, warnings = [], []
    channel_counts = {}
    invalid_native = []
    source_rows, source_frames, source_issues = normalize(root)
    if rows != source_rows:
        errors.append("Tabular JSONL differs from normalization of preserved raw observations")
    schema = read_json(root / "metadata" / "schema.json")
    if schema["table_columns"] != TABLE_COLUMNS or schema["numeric_features"] != NUMERIC:
        errors.append("Feature allowlist/schema mismatch; potential leakage")
    for run_dir in sorted((root / "raw").iterdir()):
        if not run_dir.is_dir():
            continue
        manifest_path = root / "metadata" / f"{run_dir.name}.manifest.json"
        if not manifest_path.exists():
            errors.append(f"Missing capture manifest: {run_dir.name}")
            continue
        check_manifest(run_dir, read_json(manifest_path), FINALIZED, run_dir.name, errors)
        metadata = read_json(root / "metadata" / f"{run_dir.name}.json")
        finalized = run_dir / FINALIZED
        finalized_counts = {}
        if finalized.exists():
            archive_manifest = finalized / "manifest.json"
            if archive_manifest.is_file():
                bundle = read_json(archive_manifest)
                if bundle["run_id"] != run_dir.name:
                    errors.append(f"Finalized archive run ID mismatch: {run_dir.name}")
                check_manifest(finalized, bundle["files"], archive_manifest.name,
                               f"{run_dir.name}/{FINALIZED}", errors)
                finalized_counts = bundle["capture_counts"]
                if finalized_counts.get("perception"):
                    errors.append(f"Finalized archive contains a second perception stream: {run_dir.name}")
            else:
                errors.append(f"Missing finalized archive manifest: {run_dir.name}")
        channel_counts[run_dir.name] = {}
        for channel in CHANNELS:
            events = list(channel_events(run_dir, channel))
            channel_counts[run_dir.name][channel] = len(events)
            if metadata.get("capture_counts", {}).get(channel, -1) + finalized_counts.get(channel, 0) != len(events):
                errors.append(f"Capture channel count mismatch: {run_dir.name}/{channel}")
            record_ids = [event["record_id"] for event in events]
            if len(set(record_ids)) != len(record_ids) or any(event["run_id"] != run_dir.name or event["channel"] != channel for event in events):
                errors.append(f"Invalid capture record identifiers: {run_dir.name}/{channel}")
            for event in events:
                if isinstance(event.get("payload"), dict) and event["payload"].get("parse_status") == "invalid_native_json":
                    invalid_native.append({"run_id": run_dir.name, "channel": channel, "source": event.get("source")})
        if not metadata.get("capture_complete"):
            errors.append(f"Capture did not close cleanly: {run_dir.name}")
        for key, unit in metadata.get("feature_units", {}).items():
            if key in DEFINITIONS and unit != DEFINITIONS[key][0]:
                errors.append(f"Incompatible declared unit: {run_dir.name}.{key}={unit}")
        for event in json_lines(run_dir / "perception.jsonl"):
            payload = event["payload"].get("contract", event["payload"])
            for key, unit in payload.get("feature_units", {}).items():
                if key in DEFINITIONS and unit != DEFINITIONS[key][0]:
                    errors.append(f"Incompatible payload unit: {event['record_id']}.{key}={unit}")
            if payload.get("frame") not in (None, "ENU"):
                warnings.append(f"Unrecognized coordinate frame retained: {event['record_id']}")
    ids = [r["observation_id"] for r in rows]
    if len(set(ids)) != len(ids):
        errors.append("Duplicate observation IDs")
    by_id = {r["observation_id"]: r for r in rows}
    expected_annotations = {r["observation_id"]: r for r in json_lines(root / "annotations" / "observations.jsonl")}
    canonical_annotations = {r["observation_id"]: r for r in annotations(root, rows)}
    if expected_annotations != canonical_annotations:
        errors.append("Annotation output differs from independently approved annotation source")
    for status in ("verified_normal", "independently_validated", "unknown"):
        values = list(json_lines(root / "annotations" / f"{status}.jsonl"))
        if values != [a for a in canonical_annotations.values() if a["status"] == status]:
            errors.append(f"Annotation status storage mismatch: {status}")
    if set(expected_annotations) != set(ids):
        errors.append("Annotation-to-observation coverage mismatch")
    for annotation in expected_annotations.values():
        if annotation.get("source_kind") not in (None, "simulator_reference", "approved_research_recording"):
            errors.append("Annotation source is not independent")
        if annotation.get("status") == "unknown" and annotation.get("label") is not None:
            errors.append("Unknown observation has a label")
    allowed = set(TABLE_COLUMNS)
    for row in rows:
        if set(row) != allowed:
            errors.append(f"Unexpected/missing tabular fields: {row['observation_id']}")
    csv_path = root / "tabular" / "observations.csv"
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != TABLE_COLUMNS:
            errors.append("CSV column allowlist mismatch")
        csv_rows = list(reader)
    if len(csv_rows) != len(rows):
        errors.append("CSV and JSONL row counts differ")
    else:
        for row, flat in zip(rows, csv_rows):
            if any(flat.get(k) != ("" if row[k] is None else str(row[k])) for k in TABLE_COLUMNS):
                errors.append(f"CSV and JSONL row values differ: {row['observation_id']}")
    edge_ids, timeline = [], []
    graph_ids = [graph["graph_id"] for graph in graphs]
    if len(set(graph_ids)) != len(graph_ids):
        errors.append("Duplicate graph identifiers")
    if collections.Counter(rid for graph in graphs for rid in graph["record_ids"]) != collections.Counter(frame["record_id"] for frame in source_frames):
        errors.append("Graph frame coverage mismatch; includes empty perception frames")
    links = {e["observation_id"]: e["reference_record_ids"]
             for e in json_lines(root / "reference" / "observation_links.jsonl")}
    reference_records = list(json_lines(root / "reference" / "records.jsonl"))
    canonical_references, reference_lookup = reference_index(root)
    synchronized_frames = check_synchronization(source_frames, canonical_references, errors)
    if reference_records != canonical_references:
        errors.append("Independent reference output differs from preserved raw references")
    reference_ids = {e["record_id"] for e in reference_records}
    for row in rows:
        if links.get(row["observation_id"]) != reference_lookup.get((row["run_id"], row["frame_id"]), []):
            errors.append(f"Reference synchronization mismatch: {row['observation_id']}")
    for graph in graphs:
        n, e = len(graph["node_ids"]), len(graph["observation_ids"])
        gid = graph["graph_id"]
        edge_ids.extend(graph["observation_ids"])
        if len(set(graph["node_ids"])) != n or graph.get("num_nodes") != n:
            errors.append(f"Invalid node identifiers/count: {gid}")
        if (len(graph["x"]) != n or len(graph["x_mask"]) != n
                or any(len(v) != len(NODE_FEATURES) for v in graph["x"])):
            errors.append(f"Invalid x shape: {gid}")
        if graph["x_columns"] != NODE_FEATURES or graph["edge_attr_columns"] != EDGE_FEATURES:
            errors.append(f"Unexpected graph feature columns: {gid}")
        for vector, mask in zip(graph["x"], graph["x_mask"]):
            if mask != [v is not None for v in vector]:
                errors.append(f"Invalid x missing mask: {gid}")
        for node, kind in enumerate(graph["node_types"]):
            if kind == "station" and graph["x"][node] != [1] + [None] * (len(NODE_FEATURES) - 1):
                errors.append(f"Station has unrecorded kinematic features: {gid}")
        if len(graph["edge_index"]) != 2 or any(len(v) != e for v in graph["edge_index"]):
            errors.append(f"Invalid edge_index shape: {gid}")
            continue
        for key in ("edge_attr", "edge_attr_mask", "edge_categorical", "edge_context", "annotation_refs", "reference_refs"):
            if len(graph[key]) != e:
                errors.append(f"Invalid {key} length: {gid}")
        for index, oid in enumerate(graph["observation_ids"]):
            a, b = graph["edge_index"][0][index], graph["edge_index"][1][index]
            if not isinstance(a, int) or not isinstance(b, int) or not (0 <= a < n and 0 <= b < n):
                errors.append(f"Edge outside node bounds: {gid}")
                continue
            if oid not in by_id:
                errors.append(f"Unknown observation edge: {oid}")
                continue
            row = by_id[oid]
            values = [row[k] for k in EDGE_FEATURES]
            if graph["edge_attr"][index] != values:
                errors.append(f"Edge feature/observation mismatch: {oid}")
            if graph["edge_attr_mask"][index] != [v is not None for v in values]:
                errors.append(f"Edge missing mask mismatch: {oid}")
            if graph["x"][b] != [0] + [row[k] for k in NODE_FEATURES[1:]]:
                errors.append(f"Node feature/observation mismatch: {oid}")
            if graph["node_types"][a] != "station" or graph["node_types"][b] != "observed_track":
                errors.append(f"Edge direction/type mismatch: {oid}")
            station_key = row["observer_id"] if row["observer_id"] is not None else row["record_id"]
            if graph["node_ids"][a] != scoped(row["run_id"], "station", station_key) or graph["track_keys"][b] != row["track_key"]:
                errors.append(f"Edge observer/track identity mismatch: {oid}")
            context = graph["node_coordinate_context"][b]
            if context["observer_id"] != row["observer_id"] or context["frame"] != row["coordinate_frame"]:
                errors.append(f"Coordinate/observer context mismatch: {oid}")
            if graph["timestamp"] != row["timestamp"] or graph["time_base"] != row["time_base"] or graph["run_id"] != row["run_id"]:
                errors.append(f"Graph timestamp/run mismatch: {oid}")
            if graph["annotation_refs"][index] != oid or oid not in expected_annotations:
                errors.append(f"Graph annotation reference mismatch: {oid}")
            if graph["reference_refs"][index] != links.get(oid) or any(r not in reference_ids for r in graph["reference_refs"][index]):
                errors.append(f"Graph independent reference mismatch: {oid}")
            if graph["edge_categorical"][index] != {k: row[k] for k in CATEGORICAL}:
                errors.append(f"Edge categorical mismatch: {oid}")
            if any(graph["edge_context"][index].get(k) != row[k] for k in (
                    "observer_id", "object_id", "record_id", "timestamp", "time_base",
                    "coordinate_frame", "velocity_frame", "velocity_status", "acceleration_source", "source")):
                errors.append(f"Edge provenance/validity context mismatch: {oid}")
        timeline.append({"graph_id": gid, "run_id": graph["run_id"], "timestamp": graph["timestamp"],
                         "time_base": graph["time_base"], "nodes": n, "edges": e,
                         "synchronization": graph["synchronization"]})
    if collections.Counter(edge_ids) != collections.Counter(ids):
        errors.append("Graph edges and tabular observations are not in one-to-one correspondence")
    severe = {"invalid_simulation_timestamp", "nonmonotonic_timestamp", "invalid_observer_id", "invalid_object_id", "invalid_numeric_value", "invalid_objects", "object_count_mismatch"}
    for issue in source_issues:
        if issue["kind"] in severe:
            errors.append(str(issue))
    duplicate_keys = collections.Counter((r["run_id"], r["observer_id"], r["object_id"], r["timestamp"], r["frame_id"],
                                         tuple(r[k] for k in NUMERIC)) for r in rows)
    duplicates = sum(c - 1 for c in duplicate_keys.values() if c > 1)
    if duplicates:
        warnings.append(f"{duplicates} repeated observation values retained for review")
    missing = {k: sum(r.get(k) is None for r in rows) for k in TABLE_COLUMNS}
    availability = {k: {"present": len(rows) - missing[k], "missing": missing[k],
                        "fraction_present": (len(rows) - missing[k]) / len(rows) if rows else None}
                    for k in NUMERIC + CATEGORICAL}
    timestamped = sum(r["timestamp"] is not None for r in rows)
    if timestamped < len(rows):
        warnings.append("Legacy observations lack simulation timestamps; acquisition graphs are not synchronized simulation timesteps")
    coordinate_ready = (bool(rows) and all(r["coordinate_frame"] == "ENU" and r["velocity_frame"] == "ground_ENU"
                                          for r in rows) and all(declared_origin(frame) for frame in source_frames))
    if rows and not coordinate_ready:
        warnings.append("Coordinate frame, ground velocity frame or per-frame origin is unavailable or unsupported")
    if timestamped and len(synchronized_frames) < len(source_frames):
        warnings.append("Some perception frames lack a validated reference timestamp in the same simulation clock")
    if not any(a["label"] is not None for a in expected_annotations.values()):
        warnings.append("No independent verified labels available")
    if not (root / "metadata" / "partitions.json").exists():
        warnings.append("No training/validation/test allocation: requires independent runs and explicit assignment")
    else:
        try:
            split_runs(root, read_json(root / "metadata" / "partitions.json")["runs"], persist=False)
        except ValueError as error:
            errors.append(f"Partition leakage/integrity: {error}")
    if invalid_native:
        warnings.append(f"{len(invalid_native)} malformed native JSON logs preserved as opaque raw evidence; not decoded measurements")
    annotations_count = collections.Counter(a["status"] for a in expected_annotations.values())
    report = {"passed": not errors, "errors": errors, "warnings": warnings,
              "observations": len(rows), "graphs": len(graphs), "edges": len(edge_ids),
              "capture_counts_by_run": channel_counts, "invalid_native_records": invalid_native,
              "recorded_perception_frames": len(source_frames), "empty_frames": sum(not f["observation_ids"] for f in source_frames),
              "timestamped_observations": timestamped,
              "temporal_ready": bool(rows) and not errors and all(
                  frame["timestamp"] is not None and frame["frame_id"] is not None for frame in source_frames),
              "coordinate_ready": coordinate_ready,
              "reference_time_matched_frames": len(synchronized_frames),
              "reference_time_matched_observations": sum(r["record_id"] in synchronized_frames for r in rows),
              "reference_records": len(reference_ids), "independently_linked_observations": sum(bool(v) for v in links.values()),
              "annotation_status_counts": dict(annotations_count), "missing_values": missing,
              "feature_availability": availability, "duplicate_measurements_retained": duplicates,
              "correspondence": {"one_edge_per_observation": collections.Counter(edge_ids) == collections.Counter(ids),
                                 "csv_matches_canonical": not any("CSV" in e for e in errors)},
              "units_policy": "Native producer units documented; incompatible explicit units fail; missing metadata is reported",
              "leakage_policy": "Fixed input allowlist; no reference, predictions or annotation fields in model feature arrays",
              "timeline": timeline}
    write_json(root / "reports" / "quality.json", report)
    with (root / "reports" / "counts_over_time.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["graph_id", "run_id", "timestamp", "time_base", "nodes", "edges", "synchronization"])
        writer.writeheader()
        writer.writerows(timeline)
    return report
