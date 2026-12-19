"""Golden cases use the inputs/expected verdicts of tests/cpm/test_a3.cpp, in SI."""

import math
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.config import load_config
from exfmd.contract.io import load_receiver_view
from exfmd.contract.schemas import REPORT_KEY
from exfmd.contract.validate import validate_table
from exfmd.detect.baselines.a3 import A3Policy, Engine, Sample, run_a3
from exfmd.fixtures.toy_scene import run_id_for

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "tests/fixtures/toy"
POLICY = ROOT / "configs/detect/a3.yaml"
T = 448538400500  # tests/cpm/test_a3.cpp:59, full-width time.


def obj(t=T, velocity=(1.0, 0.0), offset=(0.0, 0.0), reference=(0.0, 0.0), local=7):
    # tests/cpm/test_a3.cpp:26–31, the default measurement is 100 ms before generation.
    return Sample(local, t - 100, offset, reference, velocity)


def check(engine, sample, gen=None, now=None, receiver=101, sender=88):
    gen = sample.t_meas_ms + 100 if gen is None else gen
    return engine.evaluate(receiver, sender, gen, gen if now is None else now, [sample])[0]


def test_initialization_and_fractional_intervals():
    # tests/cpm/test_a3.cpp:60–68
    e = Engine()
    first = check(e, obj())
    assert first.action == "initialized" and first.flags["speed_consistency"] is None
    one_ms = check(e, obj(T + 1))
    assert one_ms.dt_s == 0.001 and one_ms.flags["speed_consistency"] is False
    tenth = check(e, obj(T + 101, (1.01, 0), (0.1, 0)))
    assert tenth.dt_s == 0.1 and tenth.flags["speed_consistency"] is False


def test_full_epoch_rollover():
    # tests/cpm/test_a3.cpp:69–73
    base = T - T % 65536
    e = Engine()
    check(e, obj(base + 65530))
    assert check(e, obj(base + 65630)).dt_s == 0.1
    assert e.receiver_clock[101] == base + 65630


def test_receiver_sender_and_full_width_object_identity():
    # tests/cpm/test_a3.cpp:74–82
    e = Engine()
    for receiver, sender, local in [
        (101, 2**32 - 1, 65535),
        (102, 2**32 - 1, 65535),
        (101, 89, 65535),
        (101, 88, 256),
    ]:
        check(e, obj(local=local), receiver=receiver, sender=sender)
    assert len(e.history) == 4 and (101, 2**32 - 1, 65535) in e.history
    assert check(e, obj(T + 100, local=65535), sender=2**32 - 1).flags["speed_consistency"] is False


def test_reordered_objects_and_absence_in_latest_message():
    # tests/cpm/test_a3.cpp:83–94 and 95–97
    e = Engine()
    seven, nine = obj(), obj(local=9, velocity=(2, 0))
    e.evaluate(101, 88, T, T, [seven, nine])
    check(e, replace(nine, t_meas_ms=T - 50))
    results = e.evaluate(
        101, 88, T + 100, T + 100, [replace(nine, t_meas_ms=T), replace(seven, t_meas_ms=T)]
    )
    assert [r.dt_s for r in results] == [0.05, 0.1]
    assert all(r.flags["speed_consistency"] is False for r in results)


@pytest.mark.parametrize(
    "sample,gen,now,reason",
    [
        (obj(), T, T + 1, "repeated measurement"),  # tests/cpm/test_a3.cpp:98–100
        (obj(velocity=(1.02, 0)), T, T + 2, "conflicting repeated measurement"),  # :101–102
        (obj(T - 50), T, T + 4, "out_of_order measurement"),  # tests/cpm/test_a3.cpp:103–104
        (replace(obj(), t_meas_ms=T + 151), T + 150, T + 150, "future or invalid"),  # :105–107
        (obj(T + 200), T + 200, T + 151, "future or invalid"),  # tests/cpm/test_a3.cpp:108–110
        (
            obj(T + 102),
            T + 102,
            T + 7000,
            "stale measurement/message",
        ),  # tests/cpm/test_a3.cpp:111–112
    ],
)
def test_timing_rejections_are_neutral_and_preserve_history(sample, gen, now, reason):
    e = Engine()
    check(e, obj())
    before = e.history.copy()
    r = check(e, sample, gen, now)
    assert r.reason.startswith(reason) and r.action == "rejected"
    assert r.score_fields()["ev_a3_timing_rejected"] is True
    assert r.flags["temporal_order"] is None and r.flags["speed_consistency"] is None
    assert not r.decision and e.history == before


def test_expired_history_and_gap_have_distinct_reasons():
    # tests/cpm/test_a3.cpp:113–116
    e = Engine()
    check(e, obj())
    gap = check(e, obj(T + 6000))
    assert gap.reason == "measurement gap expired" and gap.action == "initialized"
    expired = check(e, obj(T + 22000))
    assert expired.reason == "initialization" and len(e.observations) == 1


def test_missing_previous_velocity_and_absent_id():
    # tests/cpm/test_a3.cpp:117–125 and 163–166
    e = Engine()
    assert check(e, obj(velocity=None)).flags["speed_plausibility"] is None
    assert check(e, obj(T + 100)).flags["speed_consistency"] is None
    blank = check(e, obj(T + 200, velocity=None, local=None))
    assert blank.action == "rejected" and blank.score_fields()["ev_a3_n_applicable"] == 0
    assert len(e.history) == 1


@pytest.mark.parametrize(
    "before,after,offset,kind,failed",
    [
        ((1, 0), (10, 0), (0, 0), "speed_consistency", True),  # tests/cpm/test_a3.cpp:126–129
        ((-1, 1), (-1, 1), (-0.1, 0.1), "speed_consistency", False),  # :132–134
        ((-1, 1), (-1, 1), (-0.1, 0.1), "direction_consistency", False),  # :132–134
        ((-1, 1), (-1, 1), (-0.1, 0.1), "position_speed_consistency", False),  # :135
        ((1, 0), (1, 0), (10, 0), "position_speed_consistency", True),  # :136–137
        ((10, 0), (0, 10), (0, 0), "direction_consistency", True),  # :143–146
        ((10, 0), (9.5, 0), (0, 0), "speed_consistency", True),  # :147–149
        ((-10, 0.01), (-10, -0.01), (0, 0), "direction_consistency", False),  # :150–152
    ],
)
def test_golden_physical_verdicts(before, after, offset, kind, failed):
    e = Engine()
    check(e, obj(velocity=before))
    r = check(e, obj(T + 100, after, offset))
    assert r.flags[kind] is failed and (r.margins[kind] > 0) is failed
    assert r.decision is failed
    assert e.history[101, 88, 7][0].t_meas_ms == (T - 100 if failed else T)


def test_recovery_uses_last_accepted_state_and_caches_failed_observation():
    # tests/cpm/test_a3.cpp:126–131, plus a retransmission of the rejected sample.
    e = Engine()
    check(e, obj())
    bad = obj(T + 100, (10, 0))
    assert check(e, bad).decision
    repeated = check(e, bad)
    assert repeated.reason == "repeated measurement" and not repeated.decision
    recovery = check(e, obj(T + 200, offset=(0.2, 0)))
    assert recovery.dt_s == 0.2 and recovery.action == "updated"


def test_moving_origin_and_missing_or_distant_origin():
    # tests/cpm/test_a3.cpp:138–142 and 153–158
    e = Engine()
    check(e, obj())
    moved = check(e, obj(T + 100, offset=(-1, 0), reference=(1, 0)))
    assert moved.flags["position_speed_consistency"] is False
    far = check(e, obj(T + 200, reference=(502, 0)))
    assert far.flags["position_speed_consistency"] is None
    r = check(e, obj(T + 300, reference=None))
    assert r.flags["speed_consistency"] is False and r.flags["position_speed_consistency"] is None


def test_signed_measurement_delta_and_expiration_on_replay():
    # tests/cpm/test_a3.cpp:159–162 and 167–169
    e = Engine()
    old = replace(obj(), t_meas_ms=T - 1600)
    assert check(e, old, T).action == "initialized"
    assert e.history[101, 88, 7][0].t_meas_ms == T - 1600
    assert check(e, old, T, T + 14000).action == "rejected"
    assert check(e, obj(T + 16000)).reason == "initialization"


def test_clock_regression_rolls_back():
    # tests/cpm/test_a3.cpp:170–172
    e = Engine()
    check(e, obj())
    before = e.history.copy(), e.observations.copy(), e.receiver_clock.copy()
    with pytest.raises(ValueError, match="clock"):
        check(e, obj(T + 100), now=T - 1)
    assert (e.history, e.observations, e.receiver_clock) == before


def test_invalid_policy_and_transactional_batch_failures():
    # tests/cpm/test_a3.cpp:173–192. A nonfinite second sample is a technical error.
    with pytest.raises(ValueError, match="policy"):
        A3Policy(maximum_age_ms=-1)
    for second, error in [
        (obj(local=9, velocity=(math.nan, 0)), "Nonfinite"),
        (obj(local=7), "Duplicate"),
    ]:
        e = Engine()
        with pytest.raises(ValueError, match=error):
            e.evaluate(101, 88, T, T, [obj(), second])
        assert not e.history and not e.receiver_clock and not e.observations


def test_initial_speed_failure_and_disabled_checks():
    # tests/cpm/test_a3.cpp:193–196
    e = Engine()
    r = check(e, obj(velocity=(0, 100)))
    assert r.flags["speed_plausibility"] is True and not e.history
    assert r.flags["speed_consistency"] is None and r.score_fields()["score"] == 0.5
    assert r.flags["distance_plausibility"] is None and r.flags["kalman_consistency"] is None


def test_threshold_edges_and_policy_file():
    assert A3Policy() == load_config(POLICY, A3Policy)
    e = Engine()
    assert not check(e, obj(velocity=(0, 70))).decision
    e = Engine()
    check(e, obj(velocity=(0.2, 0)))
    assert check(e, obj(T + 100, (0, 0.2))).flags["direction_consistency"] is None


def test_quantisation_allowances_and_age_limits_are_inclusive():
    # TemporalPlausibility.h:121,140,154–155,164–166,173–174 use strict upper bounds.
    e = Engine()
    check(e, obj(velocity=(1, 0)))
    r = check(e, obj(T + 100, velocity=(1.31, 0), offset=(0.57, 0)))
    assert r.flags["speed_consistency"] is False and r.flags["position_speed_consistency"] is False
    e = Engine()
    check(e, obj())
    edge = check(e, obj(T + 5000))
    assert edge.dt_s == 5.0 and edge.action == "updated"
    e = Engine()
    assert check(e, replace(obj(), t_meas_ms=T - 5000), T).action == "initialized"
    assert check(e, replace(obj(), t_meas_ms=T - 5001), T).timing_rejected


@pytest.mark.parametrize(
    "name,expected_decisions,expected_repeats",
    [
        ("clean", 0, 0),
        ("benign_noise", 0, 0),
        ("naive_ghost", 80, 0),
        ("stealthy_ghost_witnessed", 0, 0),
        ("stealthy_ghost_unwitnessed", 0, 0),
        ("pos_offset_drift", 2, 0),
        ("drop_witnessed", 0, 0),
        ("replay", 0, 2),
    ],
)
def test_run_a3_on_each_receiver(name, expected_decisions, expected_repeats):
    run = run_id_for(name)
    ids = pq.read_table(DATASET / "runs" / run / "ego_sensors.parquet")["receiver_id"].to_pylist()
    decisions, timing_rejections, reasons = 0, 0, Counter()
    for receiver in ids:
        view = load_receiver_view(DATASET, run, receiver)
        scores = run_a3(view, POLICY)
        assert validate_table("scores", scores) == []
        assert scores.select(REPORT_KEY).equals(view.rx_cpm_objects.select(REPORT_KEY))
        decisions += sum(scores["decision"].to_pylist())
        timing_rejections += sum(scores["ev_a3_timing_rejected"].to_pylist())
        reasons.update(scores["ev_a3_reason"].to_pylist())
        if name == "naive_ghost":
            assert all(
                r["ev_a3_speed_plausibility"]
                for r in scores.to_pylist()
                if r["local_object_id"] == 501
            )
        if name == "pos_offset_drift":
            times = {h["msg_id"]: h["t_rx_ms"] for h in view.rx_cpm_messages.to_pylist()}
            assert all(times[r["msg_id"]] == 7000 for r in scores.to_pylist() if r["decision"])
    assert decisions == expected_decisions and reasons["repeated measurement"] == expected_repeats
    assert timing_rejections == expected_repeats


def test_empty_receiver_and_overrides():
    view = load_receiver_view(DATASET, run_id_for("clean"), 0)
    assert validate_table("scores", run_a3(view, {})) == []
    assert len(run_a3(view)) == 0
    receiver = pq.read_table(DATASET / "runs" / run_id_for("clean") / "ego_sensors.parquet")[
        "receiver_id"
    ][0].as_py()
    full = load_receiver_view(DATASET, run_id_for("clean"), receiver)
    scores = run_a3(full, {"speed_limit_m_s": 1.0})
    assert any(scores["decision"].to_pylist())
    order = pa.array(range(len(full.rx_cpm_messages) - 1, -1, -1))
    reversed_headers = replace(full, rx_cpm_messages=full.rx_cpm_messages.take(order))
    assert Counter(run_a3(reversed_headers)["ev_a3_reason"].to_pylist()) == Counter(
        run_a3(full)["ev_a3_reason"].to_pylist()
    )
