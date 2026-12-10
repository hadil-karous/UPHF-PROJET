"""Summarize validated native recordings and copy aligned CARLA screenshots."""
import argparse
import csv
import hashlib
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from .schema import TABLE_COLUMNS
from .storage import FINALIZED, channel_events, json_lines, read_json, write_json


def payload_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def run_stats(root, run, timeline, rows):
    run_dir = root / "raw" / run
    metadata = read_json(root / "metadata" / f"{run}.json")
    source = run_dir / FINALIZED / "original"
    actual = read_json(source / "report.json")
    capture = read_json(source / "visual-capture.json")
    timing = {entry["frame_id"]: entry for entry in json_lines(source / "frame-times.jsonl")}
    duration = max(f["sumo_time_s"] for f in timing.values())
    ros = actual["topic_counts"]["/carla/hero/perceived_objects"]
    cpm_copies = sum(value["count"] for topic, value in actual["topic_counts"].items()
                     if topic.endswith("/cpm"))
    integrated_payloads = Counter(
        payload_hash(event["message"]["data"]) for event in json_lines(source / "ros-messages.jsonl")
        if event["topic"].endswith("/perceived_objects"))
    passive_payloads = Counter(payload_hash(event["data"])
                               for event in json_lines(run_dir / "ros-perception-strings.jsonl"))
    passive_frames = {event["payload"]["frame_id"] for event in channel_events(run_dir, "perception")}
    fusion_frames = {read_json(path)["frame_id"] for path in (source / "fusion").glob("*.json")}
    files = list((source / "output").rglob("logjson_cpm_*.json"))
    f2md = list(channel_events(run_dir, "f2md"))
    return {
        "seed": metadata["seed"], "configured_vehicles": metadata["configured_vehicles"],
        "observed_vehicles": actual["vehicles"], "observer_ids": sorted({r["observer_id"] for r in rows}),
        "spacing_m": metadata["traffic_configuration"]["departure_spacing_m"],
        "sumo_simulated_duration_s": duration,
        "simulator_frames": len(timing), "simulation_wall_duration_s": actual["wall_seconds"],
        "simulation_step_length_s": actual["step_length_s"],
        "perception_frames_per_simulated_second": metadata["capture_counts"]["perception"] / duration,
        "carla_version": actual["carla_version"], "carla_map": actual["carla_map"],
        "sumo_version": actual["sumo_version"], "weather": actual["weather"],
        "perception_frames": metadata["capture_counts"]["perception"],
        "unique_perception_frames": len(passive_frames),
        "integrated_ros_perception_count": ros["count"],
        "integrated_only_perception_payloads": sum((integrated_payloads - passive_payloads).values()),
        "passive_only_perception_payloads": sum((passive_payloads - integrated_payloads).values()),
        "fusion_frames": len(fusion_frames), "fusion_frames_missing_in_passive_capture": len(fusion_frames - passive_frames),
        "ros_cpm_copies": metadata["capture_counts"]["cpm"], "integrated_ros_cpm_copies": cpm_copies,
        "native_cpm_tx_traces": len(list((source / "cpm-tx").glob("*.json"))),
        "native_cpm_tx_log_files": sum(p.name.startswith("logjson_cpm_tx") for p in files),
        "native_cpm_rx_log_files": sum(p.name.startswith("logjson_cpm_rx") for p in files),
        "f2md_status_events": sum(event["source"].startswith("original/f2md-events/") for event in f2md),
        "f2md_native_report_files": sum(p.name.startswith("logjson_cpm_report_") for p in files),
        "reference_actor_state_rows": sum(len(f["vehicles"]) for f in json_lines(source / "visual-states.jsonl")),
        "camera_frames": capture["counts"], "camera_errors": capture["errors"],
        "observations": len(rows), "graphs": len(timeline),
        "graph_nodes": sum(g["nodes"] for g in timeline), "edges": sum(g["edges"] for g in timeline),
    }, timing


def screenshots(root, sources):
    output = root / "reports" / "screenshots"
    output.mkdir(exist_ok=True)
    selected = []
    for run, frames in sources.items():
        attempt = root / "acquisitions" / run / "attempt-01"
        matching = defaultdict(list)
        for record in json_lines(attempt / "camera-frames.jsonl"):
            if record["frame_id"] in frames:
                matching[record["view"]].append(record)
        for view, captures in sorted(matching.items()):
            record = sorted(captures, key=lambda r: r["frame_id"])[len(captures) // 2]
            path = attempt / record["path"]
            filename = f"{run}-{view}-frame-{record['frame_id']}.png"
            shutil.copyfile(path, output / filename)
            selected.append({"run_id": run, "view": view, "frame_id": record["frame_id"],
                             "carla_time_s": record["carla_time_s"], "source": path.relative_to(root).as_posix(),
                             "screenshot": (output / filename).relative_to(root).as_posix()})
    write_json(output / "manifest.json", selected)
    return selected


def plot(root, counts, timing, graph_sizes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7), constrained_layout=True)
    run_labels = [f"Seed {run['seed']}" for run in counts.values()]
    axes[0, 0].bar(run_labels, [run["observations"] for run in counts.values()], color="#22577a")
    axes[0, 0].set_ylabel("Observations")
    for run, (times, edges) in timing.items():
        axes[0, 1].step(times, edges, where="mid", label=f"Seed {counts[run]['seed']}")
    axes[0, 1].set(xlabel="SUMO time (s)", ylabel="Observations per graph")
    axes[0, 1].legend()
    axes[1, 0].bar(list(graph_sizes), list(graph_sizes.values()), color="#398c78")
    axes[1, 0].set(xlabel="Nodes / edges per graph", ylabel="Graphs")
    axes[1, 1].bar(run_labels, [run["sumo_simulated_duration_s"] for run in counts.values()], color="#c77532")
    axes[1, 1].set_ylabel("Simulated seconds")
    fig.savefig(root / "reports" / "native_statistics.png", dpi=150)
    plt.close(fig)


def summarize(root):
    root = Path(root)
    quality = read_json(root / "reports" / "quality.json")
    if not (quality["passed"] and quality["temporal_ready"] and quality["coordinate_ready"]
            and quality["reference_time_matched_frames"] == quality["recorded_perception_frames"]):
        raise ValueError("Dataset must pass live synchronization and coordinate checks before reporting")
    rows = list(json_lines(root / "tabular" / "observations.jsonl"))
    graphs = list(json_lines(root / "graphs" / "graphs.jsonl"))
    counts, timing, frames = {}, {}, {}
    sample = []
    for run in sorted({row["run_id"] for row in rows}):
        run_rows = [r for r in rows if r["run_id"] == run]
        run_timeline = [g for g in quality["timeline"] if g["run_id"] == run]
        counts[run], frame_times = run_stats(root, run, run_timeline, run_rows)
        run_graphs = [g for g in graphs if g["run_id"] == run]
        frames[run] = {int(fid) for g in run_graphs for fid in g["frame_ids"]}
        timing[run] = ([frame_times[int(g["frame_ids"][0])]["sumo_time_s"] for g in run_graphs],
                       [len(g["observation_ids"]) for g in run_graphs])
        sample.extend(run_rows[len(run_rows)//2:len(run_rows)//2 + 3])
    with (root / "reports" / "tabular_sample.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=TABLE_COLUMNS)
        writer.writeheader()
        writer.writerows(sample)
    sizes = dict(sorted(Counter(f"{g['nodes']} / {g['edges']}" for g in quality["timeline"]).items()))
    report = {key: quality[key] for key in ("observations", "graphs", "edges", "recorded_perception_frames",
              "reference_time_matched_frames", "reference_time_matched_observations", "reference_records",
              "annotation_status_counts", "feature_availability", "missing_values")}
    report.update({
        "independent_runs": len(counts), "runs": counts,
        "simulated_duration_s": sum(run["sumo_simulated_duration_s"] for run in counts.values()),
        "graph_nodes": sum(run["graph_nodes"] for run in counts.values()),
        "graph_size_distribution": sizes, "categories": dict(Counter(row["category"] for row in rows)),
        "storage_bytes": {name: sum(p.stat().st_size for p in (root / name).rglob("*") if p.is_file())
                          for name in ("raw", "tabular", "graphs", "reference", "annotations", "metadata", "acquisitions")},
        "screenshots": screenshots(root, frames),
    })
    plot(root, counts, timing, sizes)
    write_json(root / "reports" / "native_statistics.json", report)
    print(root / "reports" / "native_statistics.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    summarize(parser.parse_args().root)
