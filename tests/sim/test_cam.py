"""M1-4 acceptance tests: localisation bias and CAM generation (exfmd.sim.cam)."""

from __future__ import annotations

import math
from dataclasses import replace

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
import pytest

from exfmd.contract.enums import ObjectClass, StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.cam import (
    CamConfig,
    LocalisationConfig,
    build_cams,
    load_messages_config,
    station_poses,
)

CFG = load_messages_config()
EXACT = LocalisationConfig(loc_sigma_m=1e-9)  # no bias: trigger tests see the true pose
CAR = int(ObjectClass.CAR)


def truth_table(actors: dict[str, dict]) -> pa.Table:
    """truth_actors from {actor_id: {role, station_id, t, x, y, heading, speed, cls}}.

    Each per-step field is a list (or a scalar repeated over t).
    """
    parts = []
    for actor_id, a in actors.items():
        n = len(a["t"])

        def arr(key, default, n=n, a=a):
            return np.broadcast_to(np.asarray(a.get(key, default), dtype=float), (n,))

        heading, speed = arr("heading", 0.0), arr("speed", 10.0)
        parts.append(
            {
                "run_id": ["r"] * n,
                "t_ms": np.asarray(a["t"], dtype=np.int64),
                "actor_id": [actor_id] * n,
                "cls": np.full(n, a.get("cls", CAR), dtype=np.uint8),
                "x": arr("x", 0.0),
                "y": arr("y", 0.0),
                "heading": heading,
                "speed": speed,
                "vx": speed * np.cos(heading),
                "vy": speed * np.sin(heading),
                "ax": np.zeros(n),
                "ay": np.zeros(n),
                "length": np.full(n, a.get("length", 4.5)),
                "width": np.full(n, a.get("width", 1.8)),
                "station_id": pa.array([a.get("station_id")] * n, pa.uint32()),
                "role": [a.get("role", "cpm_sender")] * n,
                "is_attacker": np.zeros(n, dtype=bool),
            }
        )
    schema = SCHEMAS["truth_actors"]
    return pa.concat_tables([pa.table(p, schema=schema) for p in parts])


def cams_for(actor: dict, loc=EXACT, cfg: CamConfig = CFG.cam) -> pa.Table:
    poses = station_poses(truth_table({"v": actor}), loc, np.random.default_rng(0))
    return build_cams("r", poses, cfg, loc)


T = list(range(0, 5001, 100))


def gen_times(cams: pa.Table) -> list[int]:
    return cams["t_gen_ms"].to_pylist()


# ---------------------------------------------------------------- triggers


def test_stationary_station_sends_every_1000_ms() -> None:
    cams = cams_for({"station_id": 5, "t": T, "x": 0.0, "speed": 0.0})
    assert gen_times(cams) == list(range(0, 5001, 1000))


def test_position_trigger_above_4_m() -> None:
    # 4.0 m per 100 ms would trigger only above 4 m: use 4.01 m and 3.99 m steps.
    fast = cams_for({"station_id": 5, "t": T[:6], "x": [4.01 * k for k in range(6)],
                     "speed": 0.0})  # fmt: skip
    slow = cams_for({"station_id": 5, "t": T[:6], "x": [3.99 * k for k in range(6)],
                     "speed": 0.0})  # fmt: skip
    assert gen_times(fast) == [0, 100, 200, 300, 400, 500]
    assert gen_times(slow) == [0, 200, 400]  # 7.98 m after two steps


def test_speed_trigger_above_0_5_m_s() -> None:
    up = cams_for({"station_id": 5, "t": T[:4], "speed": [0.0, 0.51, 1.02, 1.53]})
    flat = cams_for({"station_id": 5, "t": T[:4], "speed": [0.0, 0.5, 0.5, 0.5]})
    assert gen_times(up) == [0, 100, 200, 300]
    assert gen_times(flat) == [0]


def test_heading_trigger_above_4_deg_and_wraps() -> None:
    h = [math.radians(d) for d in (178.0, -177.9, -173.8)]  # 4.1 deg steps across +-180
    turn = cams_for({"station_id": 5, "t": T[:3], "heading": h, "speed": 0.0})
    small = cams_for({"station_id": 5, "t": T[:3], "speed": 0.0,
                      "heading": [math.radians(d) for d in (0.0, 3.9, 7.0)]})  # fmt: skip
    assert gen_times(turn) == [0, 100, 200]
    assert gen_times(small) == [0, 200]


def test_minimum_interval_and_roles() -> None:
    cfg = replace(CFG.cam, t_gen_cam_min_ms=300)
    cams = cams_for({"station_id": 5, "t": T[:8], "x": [10.0 * k for k in range(8)],
                     "speed": 0.0}, cfg=cfg)  # fmt: skip
    assert np.diff(gen_times(cams)).min() >= 300
    truth = truth_table({
        "s": {"station_id": 1, "role": "cpm_sender", "t": T[:3]},
        "c": {"station_id": 2, "role": "cam_only", "t": T[:3]},
        "u": {"station_id": 3, "role": "rsu", "t": T[:3], "speed": 0.0},
        "n": {"station_id": None, "role": "none", "t": T[:3]},
    })  # fmt: skip
    poses = station_poses(truth, CFG.localisation, np.random.default_rng(0))
    cams = build_cams("r", poses, CFG.cam, CFG.localisation)
    assert set(cams["station_id"].to_pylist()) == {1, 2}
    assert set(poses.role) == {1, 2, 3}


# ---------------------------------------------------------------- content


def test_cam_fields_quantised_biased_and_valid() -> None:
    truth = truth_table({"v": {"station_id": 9, "t": T, "x": [1.234567 * k for k in range(51)],
                               "y": 3.3333, "heading": 0.123456, "speed": 12.345678}})  # fmt: skip
    poses = station_poses(truth, CFG.localisation, np.random.default_rng(1))
    cams = build_cams("r", poses, CFG.cam, CFG.localisation)
    assert validate_table("cams_tx", cams) == []
    p = poses.pose[9]
    idx = np.searchsorted(p["t"], cams["t_gen_ms"].to_numpy())
    x, y = cams["x"].to_numpy(), cams["y"].to_numpy()
    assert np.abs(x - (p["x"][idx] + p["bx"][idx])).max() <= 0.005 + 1e-9
    assert np.abs(y - (p["y"][idx] + p["by"][idx])).max() <= 0.005 + 1e-9
    for col, step in (("x", 0.01), ("y", 0.01), ("speed", 0.01), ("sigma_pos", 0.01)):
        v = cams[col].to_numpy() / step
        assert np.allclose(v, np.round(v), atol=1e-6), col
    heading_deg = np.degrees(cams["heading"].to_numpy()) / 0.1
    assert np.allclose(heading_deg, np.round(heading_deg), atol=1e-6)
    assert set(cams["sigma_pos"].to_pylist()) == {CFG.localisation.loc_sigma_m}
    assert set(cams["cls"].to_pylist()) == {CAR}


# ---------------------------------------------------------------- localisation bias


def test_bias_is_stationary_ar1_with_configured_sigma_and_correlation() -> None:
    n = 200_000  # 20 000 s at 100 ms: 2000 correlation times
    truth = truth_table({"v": {"station_id": 1, "t": list(range(0, n * 100, 100)),
                               "speed": 0.0}})  # fmt: skip
    p = station_poses(truth, CFG.localisation, np.random.default_rng(7)).pose[1]
    lag = int(CFG.localisation.loc_tau_s * 10)  # steps in one correlation time
    for b in (p["bx"], p["by"]):
        assert b.std() == pytest.approx(0.5, rel=0.05)
        corr = np.corrcoef(b[:-lag], b[lag:])[0, 1]
        assert corr == pytest.approx(math.exp(-1.0), abs=0.05)
    assert abs(np.corrcoef(p["bx"], p["by"])[0, 1]) < 0.05


def test_bias_is_deterministic_by_generator() -> None:
    truth = truth_table({"a": {"station_id": 1, "t": T}, "b": {"station_id": 2, "t": T}})

    def draw(seed):
        return station_poses(truth, CFG.localisation, np.random.default_rng(seed)).pose

    a, b, c = draw(3), draw(3), draw(4)
    assert all(np.array_equal(a[s]["bx"], b[s]["bx"]) for s in (1, 2))
    assert not np.array_equal(a[1]["bx"], c[1]["bx"])
    assert not np.array_equal(a[1]["bx"], a[2]["bx"])


def test_empty_cams_table_is_valid() -> None:
    truth = truth_table({"u": {"station_id": 3, "role": "rsu", "t": T[:2], "speed": 0.0}})
    poses = station_poses(truth, CFG.localisation, np.random.default_rng(0))
    cams = build_cams("r", poses, CFG.cam, CFG.localisation)
    assert cams.num_rows == 0 and validate_table("cams_tx", cams) == []
    assert StationRole.RSU == poses.role[3]
