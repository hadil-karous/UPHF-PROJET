"""M1-3 acceptance tests: per-observer multi-object tracker (exfmd.sim.tracker)."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import REPO_ROOT, load_scenario
from exfmd.sim.sensors import CLASS_NAMES, SENSOR_CONFIG_DIR, load_suite
from exfmd.sim.tracker import (
    StationTracker,
    _Detections,
    diagnostics,
    generate,
    load_tracker_config,
    track,
)

CAR = int(CLASS_NAMES["car"])
TRUCK = int(CLASS_NAMES["truck_bus"])
STATION = 7
CFG = load_tracker_config()
# Q matched to an object that truly moves at constant velocity. The default Q is tuned for
# SUMO motion (turns, lane changes, stops) and is far larger.
CV_CFG = replace(CFG, accel_sigma={name: 0.3 for name in CLASS_NAMES})


def det_table(rows: list[dict]) -> pa.Table:
    """sensor_detections from dicts with t_ms, x, y, and optional sigma, cls, source, sensor."""
    cols = {
        "run_id": ["r"] * len(rows),
        "t_ms": [r["t_ms"] for r in rows],
        "station_id": [r.get("station", STATION) for r in rows],
        "det_id": [f"d{i}" for i in range(len(rows))],
        "sensor_id": [r.get("sensor", "front_radar") for r in rows],
        "x": [r["x"] for r in rows],
        "y": [r["y"] for r in rows],
        "cls_reported": [r.get("cls", CAR) for r in rows],
        "sigma_x": [r.get("sigma", 0.2) for r in rows],
        "sigma_y": [r.get("sigma", 0.2) for r in rows],
        "rho_xy": [0.0] * len(rows),
        "visible_frac": [1.0 if r.get("source") else 0.0 for r in rows],
        "source_actor_id": [r.get("source") for r in rows],
    }
    return pa.table(cols, schema=SCHEMAS["sensor_detections"])


def sensors_table(station: int = STATION, names=("front_radar",)) -> pa.Table:
    n = len(names)
    return pa.table(
        {
            "run_id": ["r"] * n,
            "station_id": [station] * n,
            "sensor_id": list(names),
            "sensor_type": list(names),
            "range_m": [150.0] * n,
            "fov_center_rad": [0.0] * n,
            "fov_width_rad": [6.283] * n,
        },
        schema=SCHEMAS["sensors"],
    )


def straight_line(rng, sigma=0.2, v=10.0, duration_ms=5000, source="car_1"):
    """Noisy detections of one car moving along +x at v m/s, every 100 ms."""
    rows = []
    for t in range(0, duration_ms + 1, 100):
        x, y = 10.0 + v * t / 1000.0, 5.0
        e = rng.normal(0.0, sigma, 2)
        rows.append({"t_ms": t, "x": x + e[0], "y": y + e[1], "sigma": sigma, "source": source})
    return rows


def run(rows, cfg=CFG, times=None, sensors=None):
    station_times = None if times is None else {STATION: np.asarray(times)}
    return track(det_table(rows), sensors or sensors_table(), cfg, station_times=station_times)


# ---------------------------------------------------------------- acceptance


def straight_line_ok(seed: int) -> tuple[bool, str]:
    """Exactly one confirmed track and velocity error < 0.3 m/s at every step from 2 s on."""
    tables, summary = run(straight_line(np.random.default_rng(seed)), cfg=CV_CFG)
    obs = tables["observer_tracks"].to_pandas()
    late = obs[obs.t_ms >= 2000]
    err = np.hypot(late.vx - 10.0, late.vy - 0.0)
    ok = (summary["confirmed_tracks"] == 1 and obs.local_object_id.nunique() == 1
          and len(late) == 31 and err.max() < 0.3)  # fmt: skip
    return ok, f"tracks {summary['confirmed_tracks']}, max velocity error {err.max():.3f} m/s"


def test_straight_line_one_track_velocity_error_below_0_3() -> None:
    ok, info = straight_line_ok(0)
    assert ok, info


def test_straight_line_default_q_one_consistent_track() -> None:
    """The SUMO-tuned default Q gives one track whose velocity error matches its own sigma.

    It does NOT meet 0.3 m/s (steady-state velocity sigma about 0.7 m/s per axis for a car);
    the printed value is reported in the M1-3 report.
    """
    tables, summary = run(straight_line(np.random.default_rng(0)))
    obs = tables["observer_tracks"].to_pandas()
    assert summary["confirmed_tracks"] == 1
    late = obs[obs.t_ms >= 2000]
    print(
        f"\ndefault Q, straight car: velocity error after 2 s "
        f"mean {np.hypot(late.vx - 10.0, late.vy).mean():.3f} m/s, "
        f"max {np.hypot(late.vx - 10.0, late.vy).max():.3f} m/s, "
        f"mean sigma_vx {late.sigma_vx.mean():.3f} m/s"
    )
    assert (np.abs(late.vx - 10.0) < 3 * late.sigma_vx).all()
    assert (np.abs(late.vy) < 3 * late.sigma_vy).all()


def test_single_clutter_detection_never_confirmed() -> None:
    tables, summary = run([{"t_ms": 0, "x": 20.0, "y": 0.0}], times=range(0, 3000, 100))
    assert tables["observer_tracks"].num_rows == 0
    assert summary["confirmed_tracks"] == 0 and summary["false_tracks"] == 0


def test_scattered_clutter_never_confirmed() -> None:
    """One clutter detection per step, each far from all previous ones."""
    rng = np.random.default_rng(3)
    rows = [{"t_ms": t, "x": float(x), "y": float(y)}
            for t, (x, y) in zip(range(0, 5000, 100), rng.uniform(-500, 500, (50, 2)),
                                 strict=True)]  # fmt: skip
    tables, _ = run(rows)
    assert tables["observer_tracks"].num_rows == 0


def crossing(rng, sigma=0.2):
    """Car a moves +x, car b moves +y; both reach (0, 0) at t = 2.5 s."""
    rows = []
    for t in range(0, 5001, 100):
        s = 10.0 * (t / 1000.0 - 2.5)
        for name, (x, y) in (("a", (s, 0.0)), ("b", (0.0, s))):
            e = rng.normal(0.0, sigma, 2)
            rows.append({"t_ms": t, "x": x + e[0], "y": y + e[1], "sigma": sigma, "source": name})
    return rows


def crossing_result(seed: int) -> tuple[bool, int, int]:
    """(both tracks survive, id_switches reported, source changes seen in the table)."""
    tables, summary = run(crossing(np.random.default_rng(seed)))
    obs = tables["observer_tracks"].to_pandas()
    ids = obs.local_object_id.unique()
    # Survive: two tracks, each present every step from confirmation to the end.
    survive = summary["confirmed_tracks"] == 2 and len(ids) == 2
    for lid in ids:
        t = obs[obs.local_object_id == lid].t_ms
        survive &= t.min() <= 500 and t.max() == 5000 and len(t) == (5000 - t.min()) // 100 + 1
    expected = 0
    for _, g in obs.sort_values("t_ms").groupby("local_object_id"):
        src = [s for s in g.source_actor_id if not pd.isna(s)]
        expected += sum(a != b for a, b in zip(src[:-1], src[1:], strict=True))
    return bool(survive), summary["id_switches"], expected


def test_crossing_objects_tracks_survive_and_switches_counted() -> None:
    survive, reported, expected = crossing_result(0)
    assert survive
    assert reported == expected


N_DRAWS = 200
MAX_FAILURE_RATE = 0.02


@pytest.mark.slow
def test_straight_line_and_crossing_failure_rate_over_200_draws() -> None:
    """Per-draw acceptance criteria over 200 noise draws; failures must stay <= 2 %.

    A failure comes from early outliers (about 3 sigma, twice in the first few steps): the
    young track's velocity goes wrong, the next detection fails the 99 % gate and a second
    track is born. The ID-switch count must match the table in every draw.
    """
    line_fail = [s for s in range(N_DRAWS) if not straight_line_ok(s)[0]]
    cross = [crossing_result(s) for s in range(N_DRAWS)]
    cross_fail = [s for s, (survive, _, _) in enumerate(cross) if not survive]
    print(
        f"\nstraight line: {len(line_fail)}/{N_DRAWS} draws fail (seeds {line_fail}); "
        f"crossing: {len(cross_fail)}/{N_DRAWS} draws fail (seeds {cross_fail})"
    )
    assert all(reported == expected for _, reported, expected in cross)
    assert len(line_fail) <= MAX_FAILURE_RATE * N_DRAWS
    assert len(cross_fail) <= MAX_FAILURE_RATE * N_DRAWS


def test_diagnostics_count_id_switch_fragment_and_false_track() -> None:
    schema = SCHEMAS["observer_tracks"]
    n = 8
    obs = pa.table(
        {f.name: pa.nulls(n, f.type) for f in schema}
        | {"source_actor_id": pa.array(["a", "a", "b", "b", "a", None, None, "c"])},
    )
    uids = [(1, 0), (1, 0), (1, 0), (1, 0), (1, 1), (1, 2), (1, 2), (1, 2)]
    summary = diagnostics(obs, uids, [1.0, 2.0, 3.0], CFG)
    assert summary["id_switches"] == 1  # track 0: a -> b
    assert summary["fragmentations"] == 1  # actor a on tracks 0 and 1
    assert summary["false_tracks"] == 1  # track 2: 2 of 3 rows are clutter
    assert summary["confirmed_tracks"] == 3 and summary["nis"]["n"] == 3


# ---------------------------------------------------------------- track attributes


def test_velocity_null_until_min_updates_and_age_from_confirmation() -> None:
    cfg = replace(CV_CFG, confirm_m=1, confirm_n=1)
    tables, _ = run(straight_line(np.random.default_rng(0), duration_ms=500), cfg=cfg)
    obs = tables["observer_tracks"].to_pandas().sort_values("t_ms")
    first, rest = obs.iloc[0], obs.iloc[1:]
    assert first.t_ms == 0 and np.isnan(first.vx) and np.isnan(first.sigma_vy)
    assert rest.vx.notna().all() and rest.sigma_vx.notna().all()
    assert list(obs.age_ms) == list(range(0, 501, 100))


def test_class_majority_vote_and_share() -> None:
    rows = straight_line(np.random.default_rng(1), duration_ms=700)
    for r in rows[1::4]:
        r["cls"] = TRUCK  # 2 of 8 detections are labelled truck
    tables, _ = run(rows, cfg=CV_CFG)
    last = tables["observer_tracks"].to_pandas().iloc[-1]
    assert last.cls == CAR and last.cls_conf == pytest.approx(6 / 8)


def test_source_actor_is_majority_of_last_window_and_null_for_clutter() -> None:
    rows = straight_line(np.random.default_rng(2), duration_ms=1500)
    for r in rows[-3:]:
        r["source"] = None  # last 3 of the last 5 associated detections are clutter
    tables, _ = run(rows, cfg=CV_CFG)
    obs = tables["observer_tracks"].to_pandas().sort_values("t_ms")
    assert obs.source_actor_id.iloc[-4] == "car_1"
    assert pd.isna(obs.source_actor_id.iloc[-1])


def test_track_deleted_after_max_missed() -> None:
    rows = straight_line(np.random.default_rng(4), duration_ms=1000)
    tables, _ = run(rows, cfg=CV_CFG, times=range(0, 4000, 100))
    last_t = tables["observer_tracks"]["t_ms"].to_numpy().max()
    assert last_t == 1000 + CFG.max_missed_ms - 100


def test_track_deleted_on_covariance_blow_up() -> None:
    cfg = replace(CFG, max_pos_sigma_m=0.5)  # car Q: the coasting sigma passes 0.5 m fast
    rows = straight_line(np.random.default_rng(4), duration_ms=1000)
    tables, _ = run(rows, cfg=cfg, times=range(0, 4000, 100))
    assert tables["observer_tracks"]["t_ms"].to_numpy().max() < 1000 + CFG.max_missed_ms - 100


def one_det(x: float) -> _Detections:
    return _Detections(np.array([[x, 0.0]]), np.eye(2)[None] * 0.04, np.array([CAR]), ["a"])


def test_local_object_id_wraps_at_65536_and_skips_live_ids() -> None:
    st = StationTracker(replace(CFG, confirm_m=1, confirm_n=1))
    st.next_local = 65534
    for t in (0, 100, 200):  # one more far-apart object (200 m apart) each step
        st.predict(t)
        for k in range(t // 100 + 1):
            st.update_sensor(one_det(200.0 * k), t)
        st.end_step(t)
    assert sorted(st.confirmed_rows()["local_object_id"].tolist()) == [0, 65534, 65535]
    st.next_local = 65534  # 65534, 65535 and 0 are live: the next new ID must be 1
    st.predict(300)
    for k in range(4):
        st.update_sensor(one_det(200.0 * k), 300)
    st.end_step(300)
    assert sorted(st.confirmed_rows()["local_object_id"].tolist()) == [0, 1, 65534, 65535]


def test_multi_sensor_detections_of_one_object_make_one_track() -> None:
    rng = np.random.default_rng(5)
    rows = []
    for r in straight_line(rng, duration_ms=3000):
        rows.append(r)
        e = rng.normal(0.0, 0.2, 2)
        rows.append(r | {"sensor": "front_camera", "x": r["x"] + e[0], "y": r["y"] + e[1]})
    sensors = sensors_table(names=("front_radar", "front_camera"))
    tables, summary = run(rows, cfg=CV_CFG, sensors=sensors)
    assert summary["confirmed_tracks"] == 1
    assert tables["observer_tracks"].num_rows == 31 - 2  # confirmed at the third step


# ---------------------------------------------------------------- tables


def test_tables_validate_and_ego_tracks_has_no_truth() -> None:
    tables, _ = run(crossing(np.random.default_rng(0)))
    obs, ego = tables["observer_tracks"], tables["ego_tracks"]
    assert validate_table("observer_tracks", obs) == []
    assert validate_table("ego_tracks", ego) == []
    assert "source_actor_id" not in ego.column_names
    assert ego.schema.equals(SCHEMAS["ego_tracks"])
    assert ego["receiver_id"].equals(obs["station_id"])
    for name in ego.column_names:
        if name != "receiver_id":
            assert ego[name].equals(obs[name])


def test_track_is_deterministic() -> None:
    a = run(crossing(np.random.default_rng(0)))
    b = run(crossing(np.random.default_rng(0)))
    for name in ("observer_tracks", "ego_tracks"):
        assert a[0][name].equals(b[0][name])
    assert a[1] == b[1]


def test_rejects_detections_outside_station_times() -> None:
    with pytest.raises(ValueError, match="outside its station_times"):
        run([{"t_ms": 500, "x": 0.0, "y": 0.0}], times=range(0, 400, 100))


# ---------------------------------------------------------------- SUMO runs


def digests(run_dir):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(run_dir.iterdir())}


@pytest.mark.sumo
def test_generate_is_byte_identical_and_valid(tmp_path) -> None:
    cfg = replace(
        load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml"),
        duration_s=10.0,
        warmup_s=5.0,
        seed=5,
    )
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    a, summary_a = generate(cfg, suite, CFG, tmp_path / "a")
    b, summary_b = generate(cfg, suite, CFG, tmp_path / "b")
    assert digests(a) == digests(b)
    tables = ("truth_actors", "ego_pose", "sensors", "ego_sensors", "sensor_detections",
              "observer_tracks", "ego_tracks")  # fmt: skip
    assert set(digests(a)) == {f"{n}.parquet" for n in tables} | {"static_map.geojson"}
    for name in tables:
        assert validate_table(name, pq.read_table(a / f"{name}.parquet")) == []
    obs = pq.read_table(a / "observer_tracks.parquet")
    assert obs.num_rows > 0 and summary_a["confirmed_tracks"] > 0
    assert "source_actor_id" not in pq.read_table(a / "ego_tracks.parquet").column_names
    sensing = set(pq.read_table(a / "sensors.parquet")["station_id"].to_pylist())
    assert set(obs["station_id"].to_pylist()) <= sensing
    drop = ("timings_s",)
    assert {k: v for k, v in summary_a.items() if k not in drop} == {
        k: v for k, v in summary_b.items() if k not in drop
    }


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_nis_consistent(tmp_path) -> None:
    """Matched-update NIS on the clean (clear weather) 120 s gyrovia run, default seed 1.

    Gating keeps only d2 <= chi2(2).ppf(gate_prob), so the matched-update NIS of a consistent
    filter follows chi2(2) truncated at the gate; the KS test is against that distribution.
    The KS against the untruncated chi2(2) is printed as well.
    """
    cfg = load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml")
    assert cfg.duration_s == 120.0 and cfg.seed == 1
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    assert suite.config.weather == "clear"
    _, summary = generate(cfg, suite, CFG, tmp_path)
    nis = summary["nis"]
    print(
        f"\ngyrovia 120 s seed 1: n {nis['n']}, NIS mean {nis['mean']:.4f} "
        f"(truncated chi2(2) {nis['expected_mean_truncated']:.4f}); "
        f"KS vs gated chi2(2): D {nis['ks_gated_chi2_stat']:.4f}, p {nis['ks_gated_chi2_p']:.4f}; "
        f"KS vs chi2(2): D {nis['ks_chi2_stat']:.4f}, p {nis['ks_chi2_p']:.4f}; "
        f"tracks {summary['confirmed_tracks']}, id switches {summary['id_switches']}, "
        f"fragmentations {summary['fragmentations']}, false tracks {summary['false_tracks']}, "
        f"merges {summary['merges']}; "
        + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(summary["timings_s"].items()))
    )
    assert nis["n"] > 1000
    assert nis["ks_gated_chi2_p"] > 0.05
