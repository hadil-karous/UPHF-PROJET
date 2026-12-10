"""Isolated unit fixtures are not recordings and never enter the pilot dataset."""
import copy
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.exfmd_cp.capture import SidecarWatcher
from scripts.exfmd_cp.importers import finalize_run, import_run
from scripts.exfmd_cp.pipeline import build, dump_lines, split_runs
from scripts.exfmd_cp.quality import validate
from scripts.exfmd_cp.storage import Recorder, json_lines, read_json, write_json
from scripts.exfmd_cp.visualize import visualize


def fixture(time=1.0, hits=2, speed=3.0, track=0):
    return {"schema_version": 2, "frame": "ENU", "velocity_frame": "ground_ENU",
            "time_base": "sumo_simulation_seconds", "measurement_time_s": time,
            "frame_id": int(time * 20), "reference": {"latitude": 50., "longitude": 3.},
            "objects": [{"track_id": track, "x": 3., "y": 4., "z": 0.,
                         "vx": speed, "vy": 0., "hits": hits, "class": "Car", "class_id": 1}]}


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "dataset"

    def capture(self, payloads, run="test-run", observer="station-A", meta=None):
        with Recorder(self.root, run, meta) as recorder:
            for payload in payloads:
                recorder.append("perception", payload, observer_id=observer)

    def built(self):
        rows, graphs = build(self.root)
        report = validate(self.root)
        self.assertTrue(report["passed"], report["errors"])
        return rows, graphs, report

    def test_same_stream_csv_graph_and_reference_separation(self):
        with Recorder(self.root, "test-run") as rec:
            rec.append("perception", fixture(), observer_id="station-A")
            rec.append("reference", {"frame_id": 20, "x": 999, "sumo_id": "independent-actor"})
            rec.append("f2md", {"checkfailed": 1, "label": "malicious"})
        rows, graphs, report = self.built()
        self.assertEqual(len(rows), 1)
        self.assertEqual(graphs[0]["observation_ids"], [rows[0]["observation_id"]])
        self.assertEqual(rows[0]["x"], 3)
        self.assertEqual(graphs[0]["x"][0][1], None)
        self.assertTrue(graphs[0]["reference_refs"][0])
        self.assertEqual(list(json_lines(self.root / "annotations/observations.jsonl"))[0]["label"], None)
        with (self.root / "tabular/observations.csv").open(newline="") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 1)

    def test_multi_observer_local_track_ids_never_merge(self):
        with Recorder(self.root, "test-run") as rec:
            rec.append("perception", fixture(), observer_id="A")
            rec.append("perception", fixture(), observer_id="B")
        rows, graphs, report = self.built()
        self.assertNotEqual(rows[0]["track_key"], rows[1]["track_key"])
        self.assertEqual(len(graphs), 1)
        self.assertEqual(len(graphs[0]["node_ids"]), 4)
        self.assertEqual(graphs[0]["edge_index"], [[0, 2], [1, 3]])

    def test_repeated_observations_preserved_as_individual_edges(self):
        self.capture([fixture(), fixture(), fixture()])
        rows, graphs, report = self.built()
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(graphs[0]["edge_attr"]), 3)
        self.assertEqual(len(set(graphs[0]["node_ids"])), 4)
        self.assertEqual(report["duplicate_measurements_retained"], 2)

    def test_empty_frames_and_variable_nodes(self):
        empty = fixture(1.1)
        empty["objects"] = []
        self.capture([fixture(), empty, fixture(1.2, hits=3)])
        rows, graphs, report = self.built()
        self.assertEqual([len(g["node_ids"]) for g in graphs], [2, 1, 2])
        self.assertEqual(graphs[1]["edge_index"], [[], []])
        self.assertEqual(report["empty_frames"], 1)

    def test_legacy_missing_clock_is_not_reconstructed_from_order(self):
        legacy = {"objects": [{"track_id": 0, "x": 1, "vx": 0, "vy": 0, "hits": 1}]}
        self.capture([legacy, legacy])
        rows, graphs, report = self.built()
        self.assertEqual(len(graphs), 2)
        self.assertIsNone(rows[0]["timestamp"])
        self.assertIsNone(rows[0]["coordinate_frame"])
        self.assertEqual(rows[0]["vx"], 0)
        self.assertEqual(rows[0]["velocity_status"], "tracker_initialization")
        self.assertFalse(report["temporal_ready"])

    def test_acceleration_uses_only_past_valid_ground_velocities(self):
        self.capture([fixture(1, 2, 2), fixture(1.5, 3, 3), fixture(3, 4, 4)])
        rows, graphs, report = self.built()
        self.assertIsNone(rows[0]["acceleration"])
        self.assertAlmostEqual(rows[1]["acceleration"], 2.)
        self.assertIsNone(rows[2]["acceleration"])

    def test_clock_domains_never_join_or_differentiate(self):
        a, b = fixture(), fixture(1.5, 3, 20)
        b["time_base"] = "carla_simulation_seconds"
        self.capture([a, b])
        rows, graphs, report = self.built()
        self.assertEqual(len(graphs), 2)
        self.assertIsNone(rows[1]["acceleration"])

    def test_tracker_reset_starts_new_scope(self):
        self.capture([fixture(1, 10), fixture(1.5, 1)])
        rows, graphs, report = self.built()
        self.assertNotEqual(rows[0]["track_key"], rows[1]["track_key"])
        self.assertIsNone(rows[1]["acceleration"])

    def test_missing_identifiers_preserved_and_fail_quality(self):
        p = fixture()
        p["objects"][0]["track_id"] = None
        self.capture([p], observer=None)
        rows, graphs = build(self.root)
        report = validate(self.root)
        self.assertEqual(len(rows), 1)
        self.assertFalse(report["passed"])
        self.assertIsNone(rows[0]["track_key"])

    def test_nonmonotonic_simulation_times_fail_quality(self):
        self.capture([fixture(2), fixture(1)])
        build(self.root)
        self.assertFalse(validate(self.root)["passed"])

    def test_unit_incompatibility_fails_without_silent_conversion(self):
        self.capture([fixture()], meta={"feature_units": {"x": "cm"}})
        rows, graphs = build(self.root)
        self.assertEqual(rows[0]["x"], 3)
        self.assertFalse(validate(self.root)["passed"])

    def test_raw_integrity_detects_modification(self):
        self.capture([fixture()])
        build(self.root)
        path = self.root / "raw/test-run/perception.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        self.assertIn("checksum", " ".join(validate(self.root)["errors"]))

    def test_mutated_graph_feature_and_connectivity_detected(self):
        self.capture([fixture()])
        build(self.root)
        path = self.root / "graphs/graphs.jsonl"
        graphs = list(json_lines(path))
        graphs[0]["edge_attr"][0][0] = 999
        dump_lines(path, graphs)
        self.assertIn("feature/observation mismatch", " ".join(validate(self.root)["errors"]))
        graphs[0]["edge_index"][0][0] = 999
        dump_lines(path, graphs)
        self.assertIn("outside node bounds", " ".join(validate(self.root)["errors"]))

    def test_rewired_observer_edges_are_detected(self):
        with Recorder(self.root, "test-run") as recorder:
            recorder.append("perception", fixture(), observer_id="A")
            recorder.append("perception", fixture(), observer_id="B")
        build(self.root)
        path = self.root / "graphs/graphs.jsonl"
        graphs = list(json_lines(path))
        graphs[0]["edge_index"][0] = [2, 0]
        dump_lines(path, graphs)
        self.assertIn("observer/track identity mismatch", " ".join(validate(self.root)["errors"]))

    def test_deleted_empty_graph_fails_frame_coverage(self):
        p = fixture(1.1)
        p["objects"] = []
        self.capture([fixture(), p])
        build(self.root)
        path = self.root / "graphs/graphs.jsonl"
        dump_lines(path, list(json_lines(path))[:1])
        self.assertIn("frame coverage mismatch", " ".join(validate(self.root)["errors"]))

    def test_leakage_field_injection_detected(self):
        self.capture([fixture()])
        build(self.root)
        path = self.root / "tabular/observations.jsonl"
        rows = list(json_lines(path))
        rows[0]["f2md_prediction"] = 1
        dump_lines(path, rows)
        self.assertFalse(validate(self.root)["passed"])

    def test_approved_independent_annotations_join_both_views(self):
        self.capture([fixture()])
        rows, graphs = build(self.root)
        approved = {"observation_id": rows[0]["observation_id"], "status": "verified_normal", "label": "normal",
                    "verified": True, "source_kind": "simulator_reference", "evidence_ref": "unit-fixture-only", "validator": "unit-test"}
        dump_lines(self.root / "annotations/approved.jsonl", [approved])
        self.built()
        saved = list(json_lines(self.root / "annotations/observations.jsonl"))[0]
        self.assertEqual(saved["label"], "normal")
        self.assertEqual(len(list(json_lines(self.root / "annotations/verified_normal.jsonl"))), 1)
        self.assertEqual(len(list(json_lines(self.root / "annotations/unknown.jsonl"))), 0)
        self.assertEqual(graphs[0]["annotation_refs"], [approved["observation_id"]])
        approved["source_kind"] = "f2md"
        dump_lines(self.root / "annotations/approved.jsonl", [approved])
        with self.assertRaises(ValueError):
            build(self.root)

    def test_byte_exact_import_and_no_duplicate_trace_ingestion(self):
        source = Path(self.temp.name) / "source"
        source.mkdir()
        message = {"topic": "/carla/hero/perceived_objects", "wall_monotonic": 123,
                   "message": {"data": json.dumps(fixture())}}
        original = (json.dumps(message) + "\r\n").encode()
        (source / "ros-messages.jsonl").write_bytes(original)
        (source / "fusion").mkdir()
        write_json(source / "fusion/frame-20.json", {"contract": fixture()})
        import_run(source, self.root, "imported")
        self.assertEqual((self.root / "raw/imported/original/ros-messages.jsonl").read_bytes(), original)
        self.assertEqual(self.built()[2]["observations"], 1)

    def test_sidecar_watch_preserves_revisions_without_replaying_lines(self):
        folder = Path(self.temp.name) / "native"
        folder.mkdir()
        path = folder / "events.jsonl"
        with Recorder(self.root, "watch") as recorder:
            watch = SidecarWatcher(recorder, [("f2md", folder)])
            path.write_text('{"status":"passed"}\n', encoding="utf-8")
            watch.poll()
            watch.poll()
            with path.open("a") as stream:
                stream.write('{"status":"non_evaluable"}\n')
            watch.poll(final=True)
        events = list(json_lines(self.root / "raw/watch/f2md.jsonl"))
        self.assertEqual(len(events), 2)
        self.assertEqual(len(list((self.root / "raw/watch/native").rglob("*.jsonl"))), 2)

    def test_invalid_native_cpm_is_archived_without_repair(self):
        source = Path(self.temp.name) / "source"
        folder = source / "output/GENUINE/CPM/TX"
        folder.mkdir(parents=True)
        content = b'{"CPM_TX":[{"x":1,}]}\r\n'
        (folder / "logjson_cpm_tx0.json").write_bytes(content)
        import_run(source, self.root, "imported")
        events = list(json_lines(self.root / "raw/imported/cpm.jsonl"))
        self.assertEqual(events[0]["payload"]["parse_status"], "invalid_native_json")
        self.assertEqual((self.root / "raw/imported/original/output/GENUINE/CPM/TX/logjson_cpm_tx0.json").read_bytes(), content)
        report = self.built()[2]
        self.assertEqual(len(report["invalid_native_records"]), 1)

    def test_annotations_cannot_be_relabelled_in_generated_output(self):
        self.capture([fixture()])
        build(self.root)
        path = self.root / "annotations/observations.jsonl"
        values = list(json_lines(path))
        values[0].update(status="verified_normal", label="normal", source_kind="simulator_reference")
        dump_lines(path, values)
        self.assertFalse(validate(self.root)["passed"])

    def test_same_frame_inconsistent_timestamps_fail(self):
        a, b = fixture(), fixture(1.5, 3)
        b["frame_id"] = a["frame_id"]
        self.capture([a, b])
        build(self.root)
        self.assertIn("inconsistent timestamps", " ".join(validate(self.root)["errors"]))

    def test_frame_clock_conflicts_across_observers_and_reference_fail(self):
        a, b = fixture(), fixture(1.5)
        b["frame_id"] = a["frame_id"]
        with Recorder(self.root, "live") as rec:
            rec.append("perception", a, observer_id="A")
            rec.append("perception", b, observer_id="B")
            rec.append("reference", {"frame_id": a["frame_id"], "sumo_time_s": 1.5})
            rec.append("reference", {"frame_id": a["frame_id"], "sumo_time_s": 1.6})
        build(self.root)
        report = validate(self.root)
        self.assertFalse(report["passed"])
        self.assertFalse(report["temporal_ready"])
        errors = " ".join(report["errors"])
        self.assertIn("Producer frame has inconsistent timestamps", errors)
        self.assertIn("Perception/reference timestamp mismatch", errors)
        self.assertIn("Conflicting reference timestamps", errors)

    def test_final_poll_rejects_an_unchanged_partial_record(self):
        source = Path(self.temp.name) / "sidecars"
        source.mkdir()
        (source / "frames.jsonl").write_bytes(b'{"frame_id":20}\n{"frame_id":')
        with self.assertRaisesRegex(ValueError, "Unterminated final JSONL record"):
            with Recorder(self.root, "partial") as rec:
                watcher = SidecarWatcher(rec, [("reference", source)])
                watcher.poll()
                watcher.poll(final=True)
        metadata = read_json(self.root / "metadata/partial.json")
        self.assertFalse(metadata["capture_complete"])
        self.assertEqual(metadata["capture_counts"]["reference"], 1)

    def test_finalize_keeps_reference_in_the_live_run_and_preserves_raw_perception(self):
        source = Path(self.temp.name) / "simulation"
        source.mkdir()
        frame = {"frame_id": 20, "carla_time_s": 3.0, "sumo_time_s": 1.0}
        (source / "frame-times.jsonl").write_text(json.dumps(frame) + "\n")
        (source / "positions.csv").write_text("carla_frame,sumo_time,sumo_id,x\n20,1.0,hero,3.0\n")
        dump_lines(source / "ros-messages.jsonl", [
            {"topic": "/carla/hero/perceived_objects", "message": {"data": json.dumps(fixture())}}
        ])
        write_json(source / "fusion/frame-20.json", {
            "contract": fixture(), "tracked_world": [{"track_id": 0, "score": 1.0, "x": 999.0}]
        })
        topic = "/carla/hero/perceived_objects"
        with Recorder(self.root, "live", {"topics": [[topic, "hero"]]}) as rec:
            rec.append("perception", fixture(), observer_id="hero", source=topic)
            with self.assertRaisesRegex(ValueError, "cleanly closed"):
                finalize_run(source, self.root, "live")
        path = self.root / "raw/live/perception.jsonl"
        original = path.read_bytes()
        self.assertEqual(finalize_run(source, self.root, "live")["reference"], 2)
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "already finalized"):
            finalize_run(source, self.root, "live")
        rows, graphs, report = self.built()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["score"], 1.0)
        self.assertEqual(rows[0]["x"], 3.0)
        self.assertEqual(report["capture_counts_by_run"]["live"]["reference"], 2)
        self.assertEqual(report["reference_time_matched_observations"], 1)
        self.assertEqual(len(graphs[0]["reference_refs"][0]), 2)
        archive = self.root / "raw/live/finalized/original/positions.csv"
        archive.write_bytes(archive.read_bytes() + b"\n")
        self.assertIn("checksum mismatch", " ".join(validate(self.root)["errors"]))

    def test_reference_only_run_does_not_fill_test_partition(self):
        self.capture([fixture(speed=2)], run="a")
        self.capture([fixture(speed=4)], run="b")
        self.capture([], run="c")
        with self.assertRaises(ValueError):
            split_runs(self.root, {"a": "train", "b": "validation", "c": "test"})

    def test_split_refuses_cross_run_recording_copies(self):
        for name in ("a", "b", "c"):
            self.capture([fixture()], run=name)
        with self.assertRaises(ValueError):
            split_runs(self.root, {"a": "train", "b": "validation", "c": "test"})

    def test_independent_run_split(self):
        for index, name in enumerate(("a", "b", "c")):
            self.capture([fixture(speed=index + 1)], run=name)
        split_runs(self.root, {"a": "train", "b": "validation", "c": "test"})
        self.assertEqual(read_json(self.root / "metadata/partitions.json")["runs"]["b"], "validation")

    def test_explorer_is_offline_and_script_safe(self):
        p = fixture()
        p["objects"][0]["class"] = "</script><script>unsafe()</script>"
        self.capture([p])
        self.built()
        page = visualize(self.root).read_text(encoding="utf-8")
        self.assertNotIn("<script>unsafe()", page)
        self.assertNotIn('src="https:', page)
        self.assertIn("simulation timestamp unavailable", page)

    def test_run_id_path_escape_and_capture_reuse_rejected(self):
        for value in ("../outside", "", "a/b", "C:\\other"):
            with self.assertRaises(ValueError):
                Recorder(self.root, value)
        self.capture([])
        with self.assertRaises(FileExistsError):
            Recorder(self.root, "test-run")

    def test_cli_record_stdin_and_build(self):
        event = {"channel": "perception", "observer_id": "A", "payload": fixture()}
        result = subprocess.run([sys.executable, "-m", "scripts.exfmd_cp", "--root", str(self.root),
                                 "record-stdin", "--run-id", "cli"], input=json.dumps(event) + "\n",
                                text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, "-m", "scripts.exfmd_cp", "--root", str(self.root), "build"],
                                text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
