"""Cross-PR acceptance: python -m pytest tests/detect/fixture_l1_checks.py -q -s."""

from pathlib import Path
from time import perf_counter_ns

import numpy as np

from exfmd.contract.io import list_receivers, load_labels, load_receiver_view
from exfmd.contract.schemas import REPORT_KEY
from exfmd.detect.plausibility import Plausibility
from exfmd.detect.replay import replay
from exfmd.detect.run import run_detector
from exfmd.fixtures.scenes import SCENES
from exfmd.fixtures.toy_scene import run_id_for

DATA = Path(__file__).resolve().parents[1] / "fixtures/toy"


def test_fixture_replay_and_methods():
    for scene in SCENES:
        run = run_id_for(scene)
        totals = [0, 0, 0]
        for receiver in list_receivers(DATA, run):
            view = load_receiver_view(DATA, run, receiver)
            times = [event.time_ms for event in replay(view)]
            assert times == sorted(times)
            labels = load_labels(DATA, run, receiver)["labels"].to_pandas()
            for method in ("a3", "plaus"):
                scores, *_ = run_detector(view, method)
                merged = scores.to_pandas().merge(
                    labels, on=list(REPORT_KEY), validate="one_to_one"
                )
                assert len(merged) == len(labels) == len(scores) == len(view.rx_cpm_objects)
                if method == "plaus":
                    totals[0] += len(merged)
                    totals[1] += int(merged.decision.sum())
                    totals[2] += int(merged.loc[merged.label == "malicious", "decision"].sum())
                    if scene == "clean":
                        assert not merged.decision.any()
                    if scene in ("naive_ghost", "replay"):
                        col = "ev_l1_speed" if scene == "naive_ghost" else "ev_l1_dup"
                        assert (merged.loc[merged.label == "malicious", col] > 0).all()
        print(f"{scene}: reports={totals[0]} L1_flags={totals[1]} malicious_flagged={totals[2]}")
        if scene in ("naive_ghost", "replay"):
            assert totals[2] == (80 if scene == "naive_ghost" else 2)


def test_cpu_time_per_received_cpm():
    # naive_ghost ties for most reports. Exclude disk I/O and Parquet serialization.
    times = []
    run = run_id_for("naive_ghost")
    for receiver in list_receivers(DATA, run):
        view = load_receiver_view(DATA, run, receiver)
        checker = Plausibility(view)
        for event in replay(view):
            if event.kind == "cpm":
                start = perf_counter_ns()
                for row in event.objects:
                    checker.evaluate(event, row)
                times.append((perf_counter_ns() - start) / 1e6)
    assert len(times) > 0
    med, p95 = np.percentile(times, [50, 95])
    print(f"naive_ghost L1 scoring: CPMs={len(times)} median={med:.4f} ms p95={p95:.4f} ms")
