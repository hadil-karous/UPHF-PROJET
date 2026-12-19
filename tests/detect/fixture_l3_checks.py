"""Cross-PR report: python -m pytest tests/detect/fixture_l3_checks.py -q -s."""

from pathlib import Path
from time import perf_counter_ns

import numpy as np

from exfmd.contract.io import list_receivers, load_labels, load_receiver_view
from exfmd.contract.schemas import REPORT_KEY
from exfmd.detect.evidence import Evidence
from exfmd.detect.replay import replay
from exfmd.detect.run import run_detector
from exfmd.fixtures import scenes, toy_scene

DATA = Path(__file__).resolve().parents[1] / "fixtures/toy"
COLUMNS = ["ev_l3_n_vis", "ev_l3_support", "ev_l3_contra", "ev_l3_min_d2", "ev_l3_cam_d2"]


def test_evidence_summary_per_scene():
    for scene in scenes.SCENES:
        run = toy_scene.run_id_for(scene)
        for receiver in list_receivers(DATA, run):
            view = load_receiver_view(DATA, run, receiver)
            scores, _, drops = run_detector(view, "voting")
            labels = load_labels(DATA, run, receiver)["labels"].to_pandas()
            merged = scores.to_pandas().merge(labels, on=list(REPORT_KEY), validate="one_to_one")
            table = merged.groupby(["label", "sender_id", "local_object_id"]).agg(
                n=("score", "size"),
                flagged=("decision", "sum"),
                n_vis=("ev_l3_n_vis", "median"),
                support=("ev_l3_support", "median"),
                contra_max=("ev_l3_contra", "max"),
                contra_reports=("ev_l3_contra", lambda c: int((c > 0).sum())),
            )
            positives = int(drops["decision"].to_numpy().sum()) if len(drops) else 0
            print(f"\n{scene} receiver={receiver} drops={len(drops)} positive={positives}")
            print(table.to_string())


def test_cpu_time_per_received_cpm():
    # Includes L3 state updates, scoring and drop search; excludes disk I/O.
    times = []
    for scene in ("stealthy_ghost_witnessed", "drop_witnessed"):
        run = toy_scene.run_id_for(scene)
        for receiver in list_receivers(DATA, run):
            view = load_receiver_view(DATA, run, receiver)
            evidence = Evidence(view)
            for event in replay(view):
                evidence.observe(event)
                if event.kind == "cpm":
                    start = perf_counter_ns()
                    evidence.score(event)
                    evidence.ingest(event)
                    evidence.drops(event)
                    times.append((perf_counter_ns() - start) / 1e6)
    med, p95 = np.percentile(times, [50, 95])
    print(f"\nL3 per received CPM: CPMs={len(times)} median={med:.2f} ms p95={p95:.2f} ms")
