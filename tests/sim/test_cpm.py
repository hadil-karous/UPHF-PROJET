"""M1-4 acceptance tests: CPM generation (exfmd.sim.cpm)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.enums import ObjectClass
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.cam import LocalisationConfig, load_messages_config
from exfmd.sim.cpm import build_messages, generate, select_objects
from exfmd.sim.scenario import REPO_ROOT, load_scenario
from exfmd.sim.sensors import SENSOR_CONFIG_DIR, load_suite
from exfmd.sim.tracker import load_tracker_config
from tests.sim.test_cam import truth_table

CFG = load_messages_config()
C = CFG.cpm
CAR, TRUCK = int(ObjectClass.CAR), int(ObjectClass.TRUCK_BUS)
PED, CYC = int(ObjectClass.PEDESTRIAN), int(ObjectClass.CYCLIST)
SENDER = 11


def obj(x=0.0, y=0.0, vx=10.0, vy=0.0, cls=CAR, age=0) -> dict:
    return {"x": x, "y": y, "vx": vx, "vy": vy, "cls": cls, "age_ms": age}


def sequence(steps: list[dict[int, dict]], cfg=C) -> list[dict[int, str]]:
    """Run select_objects over consecutive 100 ms checks; return the decisions per step."""
    states: dict = {}
    out, prev = [], None
    for k, objs in enumerate(steps):
        t = 100 * k
        out.append(select_objects(states, t, prev, objs, cfg))
        prev = t
    return out


# ---------------------------------------------------------------- inclusion rules


def test_vehicle_new_then_nothing_until_a_rule_fires() -> None:
    steps = [{1: obj(age=100 * k)} for k in range(10)]  # constant state
    out = sequence(steps)
    assert out[0] == {1: "new"} and all(d == {} for d in out[1:])


@pytest.mark.parametrize(
    ("change", "fires"),
    [
        ({"x": 4.0}, None),
        ({"x": 4.01}, "position"),
        ({"x": 2.0, "y": 3.47}, "position"),  # 4.0004 m diagonal
        ({"vx": 10.5}, None),
        ({"vx": 10.51}, "speed"),
        ({"vx": 10 * math.cos(math.radians(4.0)), "vy": 10 * math.sin(math.radians(4.0))}, None),
        ({"vx": 10 * math.cos(math.radians(4.1)), "vy": 10 * math.sin(math.radians(4.1))},
         "heading"),
    ],
)  # fmt: skip
def test_vehicle_thresholds(change: dict, fires: str | None) -> None:
    out = sequence([{1: obj()}, {1: obj(age=100, **change)}])
    assert out[1] == ({} if fires is None else {1: fires})


def test_vehicle_time_rule_at_1000_ms() -> None:
    out = sequence([{1: obj(cls=TRUCK, age=100 * k)} for k in range(12)])
    assert [k for k, d in enumerate(out) if d] == [0, 10]
    assert out[10] == {1: "time"}


def test_heading_rule_compares_to_last_inclusion_not_last_step() -> None:
    # 3 deg per step: no single step exceeds 4 deg, but the second step is 6 deg from inclusion.
    v = [(10 * math.cos(math.radians(a)), 10 * math.sin(math.radians(a))) for a in (0, 3, 6)]
    out = sequence([{1: obj(vx=vx, vy=vy, age=100 * k)} for k, (vx, vy) in enumerate(v)])
    assert out == [{1: "new"}, {}, {1: "heading"}]


def test_speed_and_heading_rules_skip_tracks_without_velocity() -> None:
    out = sequence([{1: obj(vx=None, vy=None)}, {1: obj(vx=None, vy=None, age=100)},
                    {1: obj(vx=30.0, vy=5.0, age=200)}])  # fmt: skip
    assert out == [{1: "new"}, {}, {}]


def test_vru_new_and_group_rule_at_500_ms() -> None:
    steps = []
    for k in range(8):
        objs = {1: obj(cls=PED, age=100 * k)}
        if k >= 3:
            objs[2] = obj(x=5.0, cls=CYC, age=100 * (k - 3))  # appears at 300 ms
        steps.append(objs)
    out = sequence(steps)
    assert out[0] == {1: "vru_new"}
    assert out[3] == {2: "vru_new"}
    assert all(out[k] == {} for k in (1, 2, 4))
    # 500 ms after VRU 1's inclusion every VRU is included, also VRU 2 (included at 300 ms).
    assert out[5] == {1: "vru_group", 2: "vru_group"}
    assert out[6] == {} and out[7] == {}


def test_vru_rules_ignore_motion_changes() -> None:
    out = sequence([{1: obj(cls=PED, vx=1.0)}, {1: obj(x=9.0, vx=3.0, cls=PED, age=100)}])
    assert out[1] == {}


def test_vehicles_do_not_trigger_the_vru_group() -> None:
    steps = [{1: obj(cls=PED, age=100 * k), 2: obj(x=50.0, age=100 * k)} for k in range(6)]
    out = sequence(steps)
    assert out[5] == {1: "vru_group"}


@pytest.mark.parametrize("reuse", ["gap", "age"])
def test_reused_local_id_counts_as_new(reuse: str) -> None:
    if reuse == "gap":  # deleted at 200 ms, the ID comes back at 300 ms
        steps = [{1: obj(age=0)}, {1: obj(age=100)}, {}, {1: obj(x=1.0, age=0)}]
        new_at = 3
    else:  # same ID at consecutive steps, but the age went down
        steps = [{1: obj(age=0)}, {1: obj(age=100)}, {1: obj(x=1.0, age=0)}]
        new_at = 2
    out = sequence(steps)
    assert out[new_at] == {1: "new"}


# ---------------------------------------------------------------- messages


def scene(n_steps: int = 60, seed: int = 0):
    """A sender driving east at 5 m/s that tracks a crossing car, a parked truck and a
    pedestrian; plus a cam_only station. Returns (observer_tracks, truth, sensors)."""
    t = np.arange(n_steps) * 100
    truth = truth_table({
        "ego": {"station_id": SENDER, "t": t, "x": 5.0 * t / 1000, "y": 0.0, "speed": 5.0},
        "cam": {"station_id": 12, "role": "cam_only", "t": t, "x": 50.0, "speed": 0.0},
    })  # fmt: skip
    rng = np.random.default_rng(seed)
    rows = []
    for tk in t.tolist():
        s = tk / 1000
        for lid, cls, x, y, vx, vy, start in (
            (1, CAR, 20.0 + 8 * s, 10.0 - 6 * s, 8.0, -6.0, 0),
            (2, TRUCK, 30.0, -5.0, 0.0, 0.0, 0),
            (3, PED, 15.0, 3.0 + 1.2 * s, 0.0, 1.2, 1000),
        ):
            if tk < start:
                continue
            e = rng.normal(0, [0.1, 0.1, 0.3, 0.3])
            rows.append({
                "run_id": "r", "t_ms": tk, "station_id": SENDER, "local_object_id": lid,
                "x": x + e[0], "y": y + e[1], "vx": vx + e[2], "vy": vy + e[3],
                "sigma_x": 0.123456, "sigma_y": 0.2, "rho_xy": 0.1, "sigma_vx": 0.456789,
                "sigma_vy": 0.5, "cls": cls, "cls_conf": 0.9, "age_ms": tk - start,
                "source_actor_id": f"a{lid}",
            })  # fmt: skip
    tracks = pa.Table.from_pylist(rows, schema=SCHEMAS["observer_tracks"])
    sensors = pa.Table.from_pylist(
        [{"run_id": "r", "station_id": SENDER, "sensor_id": n, "sensor_type": n,
          "range_m": 150.0, "fov_center_rad": 0.0, "fov_width_rad": 0.6}
         for n in ("front_radar", "front_camera")],
        schema=SCHEMAS["sensors"],
    )  # fmt: skip
    return tracks, truth, sensors


def build(seed: int = 0, cfg=CFG, **kw):
    tracks, truth, sensors = scene(**kw)
    return build_messages(tracks, truth, sensors, cfg, np.random.default_rng(seed))


def test_tables_validate_and_msg_ids_count_per_sender() -> None:
    tables, stats = build()
    for name, table in tables.items():
        assert validate_table(name, table) == [], name
    msgs = tables["cpm_messages_tx"]
    assert msgs["msg_id"].to_pylist() == [f"{SENDER}-{k}" for k in range(msgs.num_rows)]
    assert set(msgs["station_id"].to_pylist()) == {SENDER}  # cam_only sends no CPM
    counts = tables["cpm_objects_tx"].group_by("msg_id").aggregate([("msg_id", "count")])
    n = dict(zip(counts["msg_id"].to_pylist(), counts["msg_id_count"].to_pylist(), strict=True))
    assert msgs["n_objects"].to_pylist() == [n.get(m, 0) for m in msgs["msg_id"].to_pylist()]
    assert stats["cpm_messages"] == msgs.num_rows


def test_message_interval_and_sensor_info_period() -> None:
    tables, _ = build(n_steps=200)
    msgs = tables["cpm_messages_tx"]
    t = np.asarray(msgs["t_gen_ms"].to_pylist())
    gaps = np.diff(t)
    assert gaps.min() >= C.t_gen_cpm_min_ms and gaps.max() <= C.t_gen_cpm_max_ms
    info_t = [tt for tt, s in zip(t, msgs["sensor_info_json"].to_pylist(), strict=True) if s]
    assert info_t[0] == 0
    assert np.diff(info_t).min() >= C.sensor_info_period_ms
    assert np.diff(info_t).max() <= C.sensor_info_period_ms
    info = json.loads(msgs["sensor_info_json"][0].as_py())
    assert [s["sensor_id"] for s in info] == ["front_radar", "front_camera"]


def test_ref_plus_offset_reproduces_track_plus_bias() -> None:
    tracks, truth, sensors = scene()
    rng = np.random.default_rng(3)
    tables, _ = build_messages(tracks, truth, sensors, CFG, rng)
    from exfmd.sim.cam import station_poses

    pose = station_poses(truth, CFG.localisation, np.random.default_rng(3)).pose[SENDER]
    msgs = tables["cpm_messages_tx"].to_pandas().set_index("msg_id")
    objs = tables["cpm_objects_tx"].to_pandas()
    trk = tracks.to_pandas().set_index(["t_ms", "local_object_id"])
    for _, o in objs.iterrows():
        m = msgs.loc[o.msg_id]
        k = int(np.searchsorted(pose["t"], m.t_gen_ms))
        tr = trk.loc[(m.t_gen_ms, o.local_object_id)]
        assert m.ref_x + o.dx == pytest.approx(tr.x + pose["bx"][k], abs=0.01 + 1e-9)
        assert m.ref_y + o.dy == pytest.approx(tr.y + pose["by"][k], abs=0.01 + 1e-9)
        assert o.t_meas_ms == m.t_gen_ms


def test_quantisation_and_null_patterns() -> None:
    tables, _ = build()
    objs, msgs = tables["cpm_objects_tx"], tables["cpm_messages_tx"]
    grid = {"dx": 0.01, "dy": 0.01, "vx": 0.01, "vy": 0.01, "sigma_x": 0.01, "sigma_y": 0.01,
            "sigma_vx": 0.01, "sigma_vy": 0.01}  # fmt: skip
    for col, step in grid.items():
        v = objs[col].to_numpy() / step
        assert np.allclose(v, np.round(v), atol=1e-6), col
    for col in ("ref_x", "ref_y", "ref_sigma"):
        v = msgs[col].to_numpy() / 0.01
        assert np.allclose(v, np.round(v), atol=1e-6), col
    h = np.degrees(msgs["ref_heading"].to_numpy()) / 0.1
    assert np.allclose(h, np.round(h), atol=1e-6)
    df = objs.to_pandas()
    for _, g in df.groupby("cls"):
        pattern = g[["vx", "vy", "sigma_vx", "sigma_vy", "ax", "ay", "length", "width"]].isna()
        assert (pattern.nunique() == 1).all()
    assert df[["ax", "ay", "length", "width"]].isna().all().all()


def test_build_is_deterministic() -> None:
    a, sa = build(seed=5)
    b, sb = build(seed=5)
    c, _ = build(seed=6)
    for name in a:
        assert a[name].equals(b[name]), name
    assert sa == sb
    assert not a["cpm_messages_tx"]["ref_x"].equals(c["cpm_messages_tx"]["ref_x"])
    assert a["cpm_objects_tx"].equals(c["cpm_objects_tx"])  # offsets use the true pose


def test_bias_is_shared_by_cam_and_cpm() -> None:
    cfg = replace(CFG, localisation=LocalisationConfig(loc_sigma_m=2.0))
    tables, _ = build(seed=1, cfg=cfg)
    msgs = tables["cpm_messages_tx"].to_pandas().set_index("t_gen_ms")
    cams = tables["cams_tx"].to_pandas()
    cams = cams[cams.station_id == SENDER].set_index("t_gen_ms")
    common = msgs.index.intersection(cams.index)
    assert len(common) > 0
    assert np.allclose(msgs.loc[common, "ref_x"], cams.loc[common, "x"])
    assert np.allclose(msgs.loc[common, "ref_y"], cams.loc[common, "y"])


# ---------------------------------------------------------------- SUMO runs


def digests(run_dir):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(run_dir.iterdir())}


MESSAGE_TABLES = ("cpm_messages_tx", "cpm_objects_tx", "cams_tx")


@pytest.mark.sumo
def test_generate_is_byte_identical_and_valid(tmp_path) -> None:
    cfg = replace(load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml"),
                  duration_s=10.0, warmup_s=5.0, seed=5)  # fmt: skip
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    args = (suite, load_tracker_config(), CFG)
    a, _ = generate(cfg, *args, tmp_path / "a")
    b, _ = generate(cfg, *args, tmp_path / "b")
    assert digests(a) == digests(b)
    for name in MESSAGE_TABLES:
        table = pq.read_table(a / f"{name}.parquet")
        assert validate_table(name, table) == [] and table.num_rows > 0, name


def check_run(run_dir) -> None:
    """Interval, sensor-info and ref + d properties on a generated run."""
    msgs = pq.read_table(run_dir / "cpm_messages_tx.parquet").to_pandas()
    objs = pq.read_table(run_dir / "cpm_objects_tx.parquet").to_pandas()
    tracks = pq.read_table(run_dir / "observer_tracks.parquet").to_pandas()
    for _, g in msgs.sort_values("t_gen_ms").groupby("station_id"):
        gaps = np.diff(g.t_gen_ms.to_numpy())  # empty for a single-message sender
        assert ((gaps >= 100) & (gaps <= 1000)).all()
        info = g.t_gen_ms[g.sensor_info_json.notna()].to_numpy()
        assert info[0] == g.t_gen_ms.iloc[0] and (np.diff(info) >= 1000).all()
    j = objs.merge(msgs, on="msg_id").merge(
        tracks, left_on=["station_id", "t_gen_ms", "local_object_id"],
        right_on=["station_id", "t_ms", "local_object_id"], suffixes=("", "_trk"))  # fmt: skip
    assert len(j) == len(objs)
    # ref - true ego = bias; ref + d - track = bias, up to the two 0.005 m roundings.
    bias = (j.ref_x + j.dx - j.x).to_numpy()
    per_msg = j.assign(b=bias).groupby("msg_id").b.agg(["min", "max"])
    assert (per_msg["max"] - per_msg["min"]).max() <= 0.02 + 1e-9  # one bias per message
    assert np.abs(bias).max() < 5 * CFG.localisation.loc_sigma_m


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_message_statistics(tmp_path) -> None:
    cfg = load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml")
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    run_dir, summary = generate(cfg, suite, load_tracker_config(), CFG, tmp_path)
    check_run(run_dir)
    print("\n" + json.dumps(summary["messages"], indent=1))
    print({k: round(v, 1) for k, v in summary["timings_s"].items()})
