import numpy as np
import pandas as pd
import pyarrow as pa
import pytest

from exfmd.eval.bootstrap import paired_difference, run_weights
from exfmd.eval.metrics import (
    ReportMetrics,
    episode_delays,
    join_reports,
    match_drops,
    station_outcomes,
    validation_threshold,
)
from exfmd.eval.splits import assert_output_split, leave_one_attack_out


def test_twenty_reports_by_hand():
    # At ranks 1,3,6,9 we find the positives. Alarm on ranks 1..5.
    ranks = np.arange(1, 21)
    labels = np.select(
        [np.isin(ranks, [1, 3, 6, 9]), np.isin(ranks, [2, 8, 16, 17]), ranks == 20],
        ["malicious", "benign_error", "ambiguous"],
        default="genuine",
    )
    frame = pd.DataFrame(
        dict(run_id="example", label=labels, score=(21 - ranks) / 20, decision=ranks <= 5)
    )
    m = ReportMetrics(frame, ["example"]).compute(np.array([1]))
    assert (m["reports"], m["malicious"], m["ambiguous"]) == (19, 4, 1)
    assert m["precision"] == 2 / 5 and m["recall"] == 2 / 4
    assert m["fpr"] == 3 / 15 and m["fpr_genuine"] == 2 / 11 and m["fpr_benign"] == 1 / 4
    assert m["average_precision"] == pytest.approx((1 + 2 / 3 + 3 / 6 + 4 / 9) / 4)
    assert m["roc_auc"] == pytest.approx(1 - 9 / 60)
    assert m["f1"] == pytest.approx(4 / 9)
    assert m["balanced_accuracy"] == pytest.approx((0.5 + 0.8) / 2)


def test_ties_and_operating_point():
    df = pd.DataFrame(
        dict(
            label=["genuine"] * 100 + ["malicious"],
            score=[0.9, 0.9] + [0.3] * 98 + [0.99],
            split="validation",
        )
    )
    cutoff = validation_threshold(df)
    assert cutoff > 0.9 and cutoff < 0.99
    with pytest.raises(ValueError, match="validation"):
        validation_threshold(df.assign(split="test_id"))
    tied = pd.DataFrame(dict(run_id="r", label=["genuine", "malicious"], score=0.5, decision=True))
    m = ReportMetrics(tied, ["r"]).compute(np.ones(1, dtype=int))
    assert (m["average_precision"], m["roc_auc"], m["brier"], m["ece"]) == (0.5, 0.5, 0.25, 0)


def test_join_split_and_bootstrap_integrity():
    key = dict(run_id=["a", "a"], receiver_id=1, msg_id=["one", "two"], local_object_id=7)
    scores = pd.DataFrame(key).assign(method="demo", score=0.5, decision=False)
    labels = pd.DataFrame(key).assign(label="malicious", attack_type=["ghost", "drop"])
    assert len(join_reports(scores, labels.iloc[::-1])) == 2
    with pytest.raises(ValueError):
        join_reports(scores, labels.iloc[:1])
    with pytest.raises(ValueError):
        join_reports(scores, pd.concat([labels, labels]))
    with pytest.raises(ValueError, match="unexpected"):
        assert_output_split(["a", "b"], ["a"], "validation")
    assert leave_one_attack_out(pa.Table.from_pandas(labels), ["a"], "drop").tolist() == [
        True,
        False,
    ]
    with pytest.raises(ValueError):
        leave_one_attack_out(pa.Table.from_pandas(labels), ["b"], "ghost")
    left = {"a": 1.0, "b": 2.0, "c": 6.0}
    right = {"a": 0.0, "b": 1.0, "c": 3.0}
    args = (left, right, np.mean)
    point, (low, high) = paired_difference(*args)
    assert low < point < high and paired_difference(*args) == (point, (low, high))
    assert any(max(w) > 1 for w in run_weights(3, 10))
    with pytest.raises(ValueError):
        paired_difference(left, {"a": 0}, np.mean)


def test_one_to_one_drop_matching_and_time_bounds():
    headers = pd.DataFrame(
        dict(
            run_id="a",
            receiver_id=1,
            msg_id=list("ABCDE"),
            sender_id=[2, 2, 2, 2, 3],
            t_rx_ms=[0, 1000, 1001, 0, 0],
        )
    )
    targets = headers.iloc[[0, 3]][["run_id", "receiver_id", "msg_id"]].assign(
        x=[0.0, 4.0], y=0.0, episode_id="e"
    )
    pred = headers.iloc[[0, 1, 2, 4]][["run_id", "receiver_id", "msg_id"]].assign(
        x=[2.0, -3.0, 4.0, 4.0], y=0.0, decision=True
    )
    matched, counts = match_drops(pred, targets, headers)
    assert counts == (2, 2, 0)
    assert matched.alarm.all() and set(matched.t_rx_ms) == {0, 1000}


def test_episode_and_station_timing():
    reports = pd.DataFrame(
        dict(
            run_id="a",
            sender_id=[2, 2, 3, 4],
            receiver_id=1,
            episode_id=["e", "e", "f", None],
            t_rx_ms=[10, 30, 80, 20],
            alarm=[False, True, False, True],
            label=["malicious"] * 3 + ["genuine"],
        )
    )
    injections = pd.DataFrame(
        dict(run_id="a", attacker_station_id=[2, 3], episode_id=["e", "f"], t_start_ms=[5, 60])
    )
    a, b = episode_delays(reports, injections)
    assert a == 25 and np.isnan(b)
    trust = pd.DataFrame(
        dict(
            run_id="a",
            receiver_id=1,
            sender_id=[2, 3, 4],
            t_ms=[50, 100, 20],
            trust=[0.1, 0.8, 0.3],
        )
    )
    delay, accused = station_outcomes(reports, trust)
    assert delay[0] == 40 and np.isnan(delay[1]) and accused == [1]
