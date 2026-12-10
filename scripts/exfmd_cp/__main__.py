"""Run from repository root: python -m scripts.exfmd_cp --help."""
import argparse
import json
import sys
from pathlib import Path

from .importers import finalize_run, import_run
from .pipeline import build, split_runs
from .quality import validate
from .storage import Recorder, read_json, write_json
from .visualize import visualize

DEFAULT_ROOT = "datasets/exfmd_cp_v1"
REPO = Path(__file__).resolve().parents[2]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=DEFAULT_ROOT, help="Dataset directory")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import-run", help="Archive and import an existing recording")
    importer.add_argument("--source", required=True)
    importer.add_argument("--run-id", required=True)
    importer.add_argument("--observer-id", default="/carla/hero")
    importer.add_argument("--metadata", help="Explicit recorded metadata JSON")
    finalizer = commands.add_parser("finalize-run", help="Attach finalized simulator files to a closed live run")
    finalizer.add_argument("--source", required=True)
    finalizer.add_argument("--run-id", required=True)
    commands.add_parser("build", help="Generate tabular and graph views from preserved raw")
    commands.add_parser("validate", help="Recheck all on-disk data and checksums")
    commands.add_parser("visualize", help="Write a standalone offline HTML explorer")
    commands.add_parser("pilot", help="Import the existing demo-003 recording and build all artifacts")
    stdin = commands.add_parser("record-stdin", help="Append channel/payload JSON envelopes from stdin")
    stdin.add_argument("--run-id", required=True)
    stdin.add_argument("--metadata")
    ros = commands.add_parser("record-ros", help="Passive ROS2 subscriber; requires an existing ROS runtime")
    ros.add_argument("--run-id", required=True)
    ros.add_argument("--topic", action="append", required=True, metavar="TOPIC=OBSERVER")
    ros.add_argument("--cpm-topic", action="append", default=[])
    ros.add_argument("--watch", action="append", default=[], metavar="CHANNEL=DIRECTORY")
    ros.add_argument("--metadata")
    split = commands.add_parser("split", help="Explicit allocation by independent run ID")
    split.add_argument("--assignment", required=True, help="JSON mapping run IDs to train/validation/test")
    args = parser.parse_args(argv)
    root = Path(args.root)
    if args.command == "import-run":
        print(json.dumps(import_run(args.source, root, args.run_id, args.observer_id,
                                    read_json(args.metadata) if args.metadata else None), indent=2))
    elif args.command == "finalize-run":
        print(json.dumps(finalize_run(args.source, root, args.run_id), indent=2))
    elif args.command == "pilot":
        source = REPO / "results" / "integrated" / "demo-003"
        for run_id in ("integrated-demo-003", "native-f2md-probe"):
            meta = root / "metadata" / f"{run_id}.json"
            if meta.exists() and not read_json(meta).get("capture_complete"):
                raise ValueError(f"Incomplete prior capture {run_id}; preserve it and use a fresh --root")
        if not (root / "raw" / "integrated-demo-003").exists():
            import_run(source, root, "integrated-demo-003", metadata={
                "recording_limitations": ["Legacy payloads omit frame ID and simulation timestamp",
                                         "Legacy position and velocity frames are undeclared",
                                         "No independent verified observation labels",
                                         "ITS station identity not linked to ROS observer namespace"]})
        # Native F2MD probe is a different run: preserve logs without joining its
        # alerts or legacy CPM to Fusion observations from demo-003.
        if not (root / "raw" / "native-f2md-probe").exists():
            import_run(REPO / "results" / "f2md-native-probe", root, "native-f2md-probe",
                       metadata={"recording_limitations": ["Native SUMO/Artery probe; no CARLA coupling",
                                                          "Only a final perception snapshot; excluded from observation history"]})
        build(root)
        report = validate(root)
        visualize(root)
        write_json(root / "reports" / "pilot_summary.json", {
            "source": str(source), "observations": report["observations"], "graphs": report["graphs"],
            "passed": report["passed"], "temporal_ready": report["temporal_ready"],
            "limitations": report["warnings"], "simulation_started": False,
            "native_probe": "Separate run; native CPM and F2MD archived without cross-run association"})
        print(json.dumps({k: report[k] for k in ("passed", "observations", "graphs", "edges", "temporal_ready", "warnings")}, indent=2))
        return 0 if report["passed"] else 1
    elif args.command == "build":
        rows, graphs = build(root)
        report = validate(root)
        visualize(root)
        print(json.dumps({"observations": len(rows), "graphs": len(graphs), "passed": report["passed"]}))
        return 0 if report["passed"] else 1
    elif args.command == "validate":
        report = validate(root)
        print(json.dumps({k: report[k] for k in ("passed", "errors", "warnings", "observations", "graphs")}, indent=2))
        return 0 if report["passed"] else 1
    elif args.command == "visualize":
        print(visualize(root))
    elif args.command == "split":
        split_runs(root, read_json(args.assignment))
    elif args.command == "record-stdin":
        with Recorder(root, args.run_id, read_json(args.metadata) if args.metadata else None) as recorder:
            for line in sys.stdin:
                if line.strip():
                    event = json.loads(line)
                    recorder.append(event["channel"], event["payload"], observer_id=event.get("observer_id"),
                                    source=event.get("source"), acquisition_monotonic_s=event.get("acquisition_monotonic_s"))
    elif args.command == "record-ros":
        from .capture import record_ros
        topics = [tuple(value.split("=", 1)) for value in args.topic]
        sidecars = [tuple(value.split("=", 1)) for value in args.watch]
        if any(len(pair) != 2 for pair in topics + sidecars):
            parser.error("--topic and --watch values must contain '='")
        if any(channel not in ("cpm", "f2md", "reference") for channel, path in sidecars):
            parser.error("--watch channel must be cpm, f2md or reference")
        record_ros(root, args.run_id, topics, args.cpm_topic, sidecars,
                   read_json(args.metadata) if args.metadata else None)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError) as error:
        print(f"ExFMD-CP error: {error}", file=sys.stderr)
        raise SystemExit(2)
