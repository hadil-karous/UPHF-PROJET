"""M1-2 acceptance tests: probabilistic multi-sensor perception (exfmd.sim.sensors)."""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import replace

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.enums import ObjectClass
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import REPO_ROOT, load_scenario
from exfmd.sim.sensors import (
    CLASS_NAMES,
    SENSOR_CONFIG_DIR,
    SensorModel,
    generate,
    in_fov,
    load_sensor_type,
    load_suite,
    load_suite_with,
    rotate_covariance,
    scan,
    sense,
    sensor_pose,
)

TYPES = ("front_radar", "front_camera", "lidar_360", "rsu_360")
N_DRAWS = 10_000
SIZES = {"pedestrian": (0.215, 0.478), "cyclist": (1.6, 0.65), "car": (4.5, 1.8),
         "truck_bus": (12.0, 2.5)}  # fmt: skip
NO_BOXES = np.zeros((0, 5))


def model(name: str, weather: str = "clear") -> SensorModel:
    return SensorModel(load_sensor_type(SENSOR_CONFIG_DIR / f"{name}.yaml"), weather)


def targets_at(cls_name: str, r: float, bearing: float, n: int):
    length, width = SIZES[cls_name]
    row = (r * math.cos(bearing), r * math.sin(bearing), bearing, length, width)
    cls = np.full(n, int(CLASS_NAMES[cls_name]), dtype=np.uint8)
    return np.tile(row, (n, 1)), cls


def scan_once(m: SensorModel, targets, cls, rng, boresight: float = 0.0):
    return scan(
        m, np.zeros(2), boresight, targets, cls, NO_BOXES, np.full(len(targets), -1), None, rng
    )


# ---------------------------------------------------------------- field of view


def test_fov_range_and_angular_limits() -> None:
    rng_m, width = 150.0, math.radians(20.0)
    half, eps = width / 2, 1e-6

    def at(r, b):
        return [r * math.cos(b), r * math.sin(b)]

    pts = [at(rng_m - 0.01, 0), at(rng_m + 0.01, 0), at(50, half - eps), at(50, half + eps),
           at(50, -half + eps), at(50, -half - eps)]  # fmt: skip
    mask, r, _ = in_fov((0.0, 0.0), 0.0, rng_m, width, pts)
    assert mask.tolist() == [True, False, True, False, True, False]
    assert r[0] == pytest.approx(rng_m - 0.01)


def test_fov_wraps_at_pi() -> None:
    width = math.radians(20.0)
    boresight = math.pi - 0.05  # looking west, just short of +pi
    inside = [math.cos(-math.pi + 0.05) * 30, math.sin(-math.pi + 0.05) * 30]  # 0.1 rad off
    outside = [math.cos(-math.pi + 0.2) * 30, math.sin(-math.pi + 0.2) * 30]  # 0.25 rad off
    behind = [30.0, 0.0]
    mask, _, _ = in_fov((0.0, 0.0), boresight, 70.0, width, [inside, outside, behind])
    assert mask.tolist() == [True, False, False]
    # Boresight -pi + 0.05 (just past -pi): points 0.1 rad either side of it straddle +/- pi.
    left = [math.cos(math.pi - 0.05) * 30, math.sin(math.pi - 0.05) * 30]  # 0.1 rad off
    far = [math.cos(math.pi - 0.15) * 30, math.sin(math.pi - 0.15) * 30]  # 0.2 rad off
    mask, _, _ = in_fov((0.0, 0.0), -math.pi + 0.05, 70.0, width, [left, far])
    assert mask.tolist() == [True, False]


def test_omnidirectional_fov_only_limits_range() -> None:
    pts = [[-59.9, 0.0], [0.0, 59.9], [42.0, -42.0], [60.1, 0.0]]
    mask, _, _ = in_fov((0.0, 0.0), 1.0, 60.0, 2 * math.pi, pts)
    assert mask.tolist() == [True, True, True, False]


def test_sensor_pose_uses_mount() -> None:
    radar = load_sensor_type(SENSOR_CONFIG_DIR / "front_radar.yaml")
    origin, boresight = sensor_pose(radar, 10.0, 5.0, math.pi / 2, 4.5)  # heading north
    assert origin == pytest.approx([10.0, 5.0 + 2.25 + radar.mount.x])
    assert boresight == pytest.approx(math.pi / 2)


@pytest.mark.parametrize("name", TYPES)
def test_targets_beyond_range_or_fov_are_never_detected(name: str) -> None:
    m = model(name)
    rng = np.random.default_rng(3)
    beyond, cls = targets_at("car", m.cfg.range_m + 0.01, 0.0, 2000)
    assert (scan_once(m, beyond, cls, rng).source_index < 0).all()  # only clutter
    if m.cfg.fov_width_rad < 2 * math.pi:
        side, cls = targets_at("car", 20.0, m.cfg.fov_width_rad / 2 + 0.01, 2000)
        assert (scan_once(m, side, cls, rng).source_index < 0).all()
    inside, cls = targets_at("car", m.cfg.range_m - 0.01, 0.0, 2000)
    assert (scan_once(m, inside, cls, rng).source_index >= 0).any()


# ---------------------------------------------------------------- statistics


@pytest.mark.parametrize("name", TYPES)
@pytest.mark.parametrize("cls_name", list(CLASS_NAMES))
def test_empirical_pd_and_sigma_match_config(name: str, cls_name: str) -> None:
    m = model(name)
    cfg = m.cfg
    rng = np.random.default_rng(20261214)
    cls_id = int(CLASS_NAMES[cls_name])
    for frac in (0.3, 0.8):  # plateau (pd0) and the linear decay zone
        r = frac * cfg.range_m
        targets, cls = targets_at(cls_name, r, 0.0, N_DRAWS)
        res = scan_once(m, targets, cls, rng)
        real = res.source_index >= 0
        expected_pd = float(m.pd(np.array([cls_id]), np.array([r]))[0])
        assert real.sum() / N_DRAWS == pytest.approx(expected_pd, rel=0.05)
        sig_r, sig_t = (float(s[0]) for s in m.sigmas(np.array([cls_id]), np.array([r])))
        err_r, err_t = res.x[real] - r, res.y[real]  # bearing 0: radial = x, tangential = y
        assert np.std(err_r) == pytest.approx(sig_r, rel=0.05)
        assert np.std(err_t) == pytest.approx(sig_t, rel=0.05)
        np.testing.assert_allclose(res.sigma_x[real], sig_r)
        np.testing.assert_allclose(res.sigma_y[real], sig_t)
        np.testing.assert_allclose(res.rho_xy[real], 0.0, atol=1e-12)
    assert m.pd(np.array([cls_id]), np.array([cfg.range_m]))[0] == pytest.approx(
        cfg.pd_min[cls_name]
    )


def test_weather_scales_pd_and_sigma() -> None:
    clear, fog = model("front_camera"), model("front_camera", "fog")
    rng = np.random.default_rng(5)
    targets, cls = targets_at("car", 20.0, 0.0, N_DRAWS)
    res = scan_once(fog, targets, cls, rng)
    real = res.source_index >= 0
    pd_clear = clear.pd(cls[:1].astype(int), np.array([20.0]))[0]
    w = fog.cfg.weather["fog"]
    assert real.sum() / N_DRAWS == pytest.approx(pd_clear * w.pd_scale, rel=0.05)
    sig_clear = clear.sigmas(cls[:1].astype(int), np.array([20.0]))[0][0]
    assert np.std(res.x[real] - 20.0) == pytest.approx(sig_clear * w.sigma_scale, rel=0.05)


def test_partial_visibility_scales_pd_and_min_visible_gates() -> None:
    m = model("front_camera")
    cls = np.array([int(ObjectClass.CAR)])
    assert m.pd(cls, np.array([10.0]), 0.5)[0] == pytest.approx(0.5 * m.cfg.pd0["car"])


def test_rotated_covariance_matches_sampled_errors() -> None:
    m = model("front_radar")
    rng = np.random.default_rng(11)
    bearing = math.radians(35.0)
    targets, cls = targets_at("car", 100.0, bearing, N_DRAWS)
    res = scan_once(m, targets, cls, rng, boresight=bearing)
    real = res.source_index >= 0
    err = np.stack([res.x[real] - targets[0, 0], res.y[real] - targets[0, 1]])
    emp = np.cov(err)
    sx, sy, rho = res.sigma_x[real][0], res.sigma_y[real][0], res.rho_xy[real][0]
    assert math.sqrt(emp[0, 0]) == pytest.approx(sx, rel=0.05)
    assert math.sqrt(emp[1, 1]) == pytest.approx(sy, rel=0.05)
    assert emp[0, 1] / math.sqrt(emp[0, 0] * emp[1, 1]) == pytest.approx(rho, abs=0.03)
    # Closed form: rotating diag(sr^2, st^2) by the bearing.
    sr, st = m.sigmas(cls[:1].astype(int), np.array([100.0]))
    assert (sx, sy, rho) == pytest.approx(
        tuple(float(v[0]) for v in rotate_covariance(sr, st, np.array([bearing])))
    )


@pytest.mark.parametrize("name", TYPES)
def test_clutter_count_mean_matches_rate_and_lies_in_fov(name: str) -> None:
    m = model(name)
    rng = np.random.default_rng(7)
    counts, xs, ys = [], [], []
    for _ in range(N_DRAWS):
        res = scan_once(m, NO_BOXES, np.zeros(0, dtype=np.uint8), rng, boresight=0.3)
        counts.append(len(res))
        xs.extend(res.x.tolist())
        ys.extend(res.y.tolist())
        assert (res.source_index == -1).all() and (res.visible_frac == 0).all()
    assert np.mean(counts) == pytest.approx(m.clutter_mean, rel=0.05)
    mask, _, _ = in_fov((0.0, 0.0), 0.3, m.cfg.range_m + 1e-9, m.cfg.fov_width_rad,
                        np.column_stack([xs, ys]))  # fmt: skip
    assert mask.all()


def test_confusion_matrix_frequencies() -> None:
    m = model("front_radar")
    rng = np.random.default_rng(13)
    for true_name, row in m.cfg.confusion.items():
        targets, cls = targets_at(true_name, 20.0, 0.0, N_DRAWS)
        res = scan_once(m, targets, cls, rng)
        reported = res.cls_reported[res.source_index >= 0]
        for name, p in row.items():
            share = np.mean(reported == int(CLASS_NAMES[name]))
            assert share == pytest.approx(p, abs=0.02)


# ---------------------------------------------------------------- run-level tables


def synthetic_truth(steps: int = 20) -> pa.Table:
    """Two CPM senders facing each other, a car, a pedestrian, a CAM-only car and an RSU."""
    actors = [  # actor_id, cls, x, y, heading, length, width, station_id, role
        ("a_sender", 3, 0.0, 0.0, 0.0, 4.5, 1.8, 111, "cpm_sender"),
        ("b_car", 3, 30.0, 0.0, 0.0, 4.5, 1.8, None, "none"),
        ("c_ped", 1, 20.0, 4.0, 1.0, 0.215, 0.478, None, "none"),
        ("d_sender", 4, 60.0, 0.0, math.pi, 12.0, 2.5, 222, "cpm_sender"),
        ("e_camonly", 3, 40.0, -3.5, 0.0, 4.5, 1.8, 444, "cam_only"),
        ("rsu_0", 0, 30.0, 15.0, 0.0, 1.0, 1.0, 333, "rsu"),
    ]
    rows = []
    for k in range(steps):
        for aid, cls, x, y, h, length, width, sid, role in actors:
            moving = role != "rsu"
            rows.append({
                "run_id": "synthetic-run", "t_ms": 100 * k, "actor_id": aid, "cls": cls,
                "x": x + (0.5 * k if moving else 0.0), "y": y, "heading": h,
                "speed": 5.0 if moving else 0.0, "vx": 0.0, "vy": 0.0, "ax": 0.0, "ay": 0.0,
                "length": length, "width": width, "station_id": sid, "role": role,
                "is_attacker": False,
            })  # fmt: skip
    return pa.Table.from_pylist(rows, schema=SCHEMAS["truth_actors"])


EMPTY_MAP = {"type": "FeatureCollection", "features": []}


def test_sense_tables_pass_contract_and_respect_roles() -> None:
    suite = load_suite_with(load_suite(SENSOR_CONFIG_DIR / "suites.yaml"), cpm_sender_lidar=True)
    tables = sense(synthetic_truth(), EMPTY_MAP, suite, np.random.default_rng(1))
    for name, table in tables.items():
        assert validate_table(name, table) == []
        assert table.column_names == SCHEMAS[name].names
    sensors = tables["sensors"].to_pandas()
    assert sorted(sensors.groupby("station_id").sensor_id.apply(sorted).items()) == [
        (111, ["front_camera", "front_radar", "lidar_360"]),
        (222, ["front_camera", "front_radar", "lidar_360"]),
        (333, ["rsu_360"]),
    ]  # the CAM-only station 444 has no sensors
    ego = tables["ego_sensors"].to_pandas()
    assert ego.rename(columns={"receiver_id": "station_id"}).equals(sensors)
    det = tables["sensor_detections"].to_pandas()
    owner = {111: "a_sender", 222: "d_sender", 333: "rsu_0"}
    assert not (det.source_actor_id == det.station_id.map(owner)).any()  # never itself
    assert not det.source_actor_id.isin(["rsu_0"]).any()  # RSUs are not perceivable
    assert set(det.station_id) <= {111, 222, 333}
    assert sorted(det.t_ms.unique()) == list(range(0, 2000, 100))  # 10 Hz, aligned to t_ms
    assert (det.source_actor_id == "c_ped").any()  # a pedestrian in view is detected


def test_sense_is_deterministic_by_seed() -> None:
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    truth = synthetic_truth()
    a = sense(truth, EMPTY_MAP, suite, np.random.default_rng(42))
    b = sense(truth, EMPTY_MAP, suite, np.random.default_rng(42))
    c = sense(truth, EMPTY_MAP, suite, np.random.default_rng(43))
    for name in a:
        assert a[name].equals(b[name])
    assert not a["sensor_detections"].equals(c["sensor_detections"])


def test_occluded_target_is_not_detected_in_run() -> None:
    """A truck placed between a_sender and b_car hides b_car from a_sender."""
    truth = synthetic_truth(steps=30).to_pandas()
    blocker = truth[truth.actor_id == "b_car"].copy()
    blocker["actor_id"], blocker["cls"] = "blocker", 4
    blocker["x"] -= 12.0
    blocker["length"], blocker["width"] = 12.0, 3.0
    table = pa.Table.from_pandas(
        pd_concat(truth, blocker).sort_values(["t_ms", "actor_id"]),
        schema=SCHEMAS["truth_actors"],
        preserve_index=False,
    )
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    det = sense(table, EMPTY_MAP, suite, np.random.default_rng(2))["sensor_detections"]
    det = det.to_pandas()
    from_a = det[(det.station_id == 111) & (det.source_actor_id == "b_car")]
    assert from_a.empty
    assert (det[det.station_id == 111].source_actor_id == "blocker").any()


def pd_concat(*frames):
    import pandas as pd

    return pd.concat(frames, ignore_index=True)


@pytest.mark.parametrize("network", ["gyrovia", "intersection", "highway"])
def test_rsu_positions_are_outside_buildings(network: str) -> None:
    import json

    from exfmd.sim.occlusion import BuildingIndex

    cfg = load_scenario(REPO_ROOT / "configs" / "scenarios" / f"{network}_default.yaml")
    index = BuildingIndex.from_static_map(json.loads(cfg.static_map_file.read_text()))
    assert not index.contains(np.array(cfg.rsu_positions)).any()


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
    a, _ = generate(cfg, suite, tmp_path / "a")
    b, _ = generate(cfg, suite, tmp_path / "b")
    c, _ = generate(replace(cfg, seed=6), suite, tmp_path / "c")
    tables = ("truth_actors", "ego_pose", "sensors", "ego_sensors", "sensor_detections")
    expected = {f"{n}.parquet" for n in tables} | {"static_map.geojson"}
    assert set(digests(a)) == expected
    assert digests(a) == digests(b)
    assert digests(a)["sensor_detections.parquet"] != digests(c)["sensor_detections.parquet"]
    for name in expected - {"static_map.geojson"}:
        table = pq.read_table(a / name)
        assert validate_table(name.removesuffix(".parquet"), table) == []
    det = pq.read_table(a / "sensor_detections.parquet").to_pandas()
    pose = pq.read_table(a / "ego_pose.parquet").to_pandas()
    assert set(det.station_id) <= set(pose.receiver_id)
    assert set(det.t_ms) <= set(pose.t_ms)


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_all_sensors_under_3_minutes(tmp_path) -> None:
    cfg = load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml")
    assert cfg.duration_s == 120.0
    suite = load_suite_with(load_suite(SENSOR_CONFIG_DIR / "suites.yaml"), cpm_sender_lidar=True)
    start = time.perf_counter()
    run_dir, timings = generate(cfg, suite, tmp_path)
    elapsed = time.perf_counter() - start
    rows = pq.read_table(run_dir / "sensor_detections.parquet").num_rows
    print(
        f"\ngyrovia 120 s, all sensors: {elapsed:.1f} s wall, {rows} detections; "
        + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(timings.items()))
    )
    assert elapsed < 180.0
