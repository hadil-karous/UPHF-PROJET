"""Cross-PR acceptance: python -m pytest tests/detect/fixture_l2_checks.py -q -s."""

from pathlib import Path

from exfmd.contract.io import list_receivers, load_labels, load_receiver_view
from exfmd.contract.schemas import REPORT_KEY
from exfmd.detect import run
from exfmd.detect.temporal import Temporal
from exfmd.fixtures import scenes, toy_scene


def test_clean_and_drift_cusum():
    data = Path(__file__).resolve().parents[1] / "fixtures/toy"
    h = Temporal().h
    for scene in ("clean", "pos_offset_drift"):
        run_id = toy_scene.run_id_for(scene)
        delays = []
        for receiver in list_receivers(data, run_id):
            view = load_receiver_view(data, run_id, receiver)
            scores, *_ = run.run_detector(view, "plaus_nis")
            if scene == "clean":
                assert not (scores.to_pandas().ev_l2_cusum > h).any()
                continue
            labels = load_labels(data, run_id, receiver)["labels"].to_pandas()
            timed = (
                scores.to_pandas()
                .merge(labels, on=list(REPORT_KEY), validate="one_to_one")
                .merge(
                    view.rx_cpm_objects.select([*REPORT_KEY, "t_rx_ms"]).to_pandas(),
                    on=list(REPORT_KEY),
                    validate="one_to_one",
                )
            )
            affected = timed[timed.label == "malicious"]
            if not affected.empty:
                first = affected.loc[affected.ev_l2_cusum > h, "t_rx_ms"].min()
                assert scenes.SCENES[scene].start_ms <= first < scenes.SCENES[scene].stop_ms
                delays.append(int(first - scenes.SCENES[scene].start_ms))
        if scene == "pos_offset_drift":
            assert len(delays) == 2
            print(f"drift CUSUM detection delays per affected receiver (ms): {delays}")
