"""M1-1 acceptance tests: SUMO scenarios and the deterministic truth recorder."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow.parquet as pq
import pytest

from exfmd.contract.config import config_hash
from exfmd.contract.enums import ObjectClass, StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import sumo_angle_to_heading
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import REPO_ROOT, ScenarioConfig, load_scenario
from exfmd.sim.truth import _Roles, front_to_centre, record_truth, run_id_for, simulate

CONFIGS = REPO_ROOT / "configs" / "scenarios"
NETWORKS = ("gyrovia", "intersection", "highway")
TABLES = ("truth_actors", "ego_pose")


def default(network: str, **changes) -> ScenarioConfig:
    return replace(load_scenario(CONFIGS / f"{network}_default.yaml"), **changes)


def file_digests(run_dir: Path) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(run_dir.iterdir())
        if p.is_file()
    }


# ---------------------------------------------------------------- fast unit tests


@pytest.mark.parametrize(
    ("sumo_angle", "expected"),
    [(90.0, 0.0), (0.0, math.pi / 2), (270.0, math.pi), (180.0, -math.pi / 2)],
)
def test_heading_convention_from_sumo_angle(sumo_angle: float, expected: float) -> None:
    # SUMO angle: clockwise degrees from north. East = 90 deg -> 0 rad, north = 0 deg -> pi/2.
    assert math.isclose(sumo_angle_to_heading(sumo_angle), expected, abs_tol=1e-12)


@pytest.mark.parametrize("heading", [0.0, math.pi / 2, math.pi, -math.pi / 2, 0.7, -2.4])
def test_centre_is_front_minus_half_length_along_heading(heading: float) -> None:
    fx, fy, length = 10.0, -3.0, 4.5
    cx, cy = front_to_centre(fx, fy, heading, length)
    assert math.isclose(math.hypot(fx - cx, fy - cy), length / 2, rel_tol=1e-12)
    # The front lies ahead of the centre along the heading.
    assert math.isclose(fx - cx, length / 2 * math.cos(heading), abs_tol=1e-12)
    assert math.isclose(fy - cy, length / 2 * math.sin(heading), abs_tol=1e-12)


def test_centre_east_and_north_examples() -> None:
    assert front_to_centre(100.0, 5.0, 0.0, 4.0) == pytest.approx((98.0, 5.0))
    assert front_to_centre(100.0, 5.0, math.pi / 2, 4.0) == pytest.approx((100.0, 3.0))


def test_role_draws_match_shares_and_station_ids_are_unique() -> None:
    cfg = default("intersection")
    roles = _Roles(cfg, np.random.default_rng(1), np.random.default_rng(2))
    drawn = [roles.assign(ObjectClass.CAR) for _ in range(20000)]
    share = {r: sum(a.role == r for a in drawn) / len(drawn) for r in StationRole}
    assert share[StationRole.CPM_SENDER] == pytest.approx(cfg.penetration, abs=0.02)
    assert share[StationRole.CAM_ONLY] == pytest.approx(cfg.cam_only_share, abs=0.02)
    senders = [a for a in drawn if a.role == StationRole.CPM_SENDER]
    assert np.mean([a.is_attacker for a in senders]) == pytest.approx(cfg.attacker_share, abs=0.02)
    assert not any(a.is_attacker for a in drawn if a.role != StationRole.CPM_SENDER)
    ids = [a.station_id for a in drawn if a.station_id is not None]
    assert len(ids) == len(set(ids)) and all(0 < i < 2**32 for i in ids)
    for cls in (ObjectClass.PEDESTRIAN, ObjectClass.CYCLIST):
        assert roles.assign(cls).role == StationRole.NONE


def test_configs_load_and_run_ids() -> None:
    for network in NETWORKS:
        cfg = default(network)
        assert cfg.network == network and cfg.net_file.is_file() and cfg.static_map_file.is_file()
        assert run_id_for(cfg) == f"{network}-{config_hash(cfg)[:8]}-s{cfg.seed}"
    assert config_hash(default("gyrovia")) != config_hash(default("gyrovia", seed=2))
    with pytest.raises(ValueError):
        default("gyrovia", penetration=0.9, cam_only_share=0.2)


@pytest.mark.parametrize("network", NETWORKS)
def test_static_maps_follow_contract(network: str) -> None:
    from exfmd.contract.validate import _static_map

    payload = json.loads((REPO_ROOT / "networks" / network / "static_map.geojson").read_text())
    assert _static_map(payload)
    layers = {f["properties"]["layer"] for f in payload["features"]}
    assert {"buildings", "drivable"} <= layers
    if network != "highway":
        assert "walkable" in layers


# ---------------------------------------------------------------- SUMO runs


@pytest.fixture(scope="module")
def short_runs(tmp_path_factory) -> dict[str, Path]:
    """Gyrovia, 20 s after a 5 s warmup: seed 7 twice (separate datasets), seed 8 once."""
    base = default("gyrovia", duration_s=20.0, warmup_s=5.0)
    root = tmp_path_factory.mktemp("short")
    return {
        "a": record_truth(replace(base, seed=7), root / "a"),
        "b": record_truth(replace(base, seed=7), root / "b"),
        "c": record_truth(replace(base, seed=8), root / "c"),
    }


@pytest.mark.sumo
def test_same_seed_gives_identical_files_and_different_seed_differs(short_runs) -> None:
    a, b, c = (file_digests(short_runs[k]) for k in "abc")
    assert set(a) == {"truth_actors.parquet", "ego_pose.parquet", "static_map.geojson"}
    assert a == b
    assert a["truth_actors.parquet"] != c["truth_actors.parquet"]
    assert a["ego_pose.parquet"] != c["ego_pose.parquet"]


@pytest.mark.sumo
def test_tables_pass_contract_and_have_no_extra_columns(short_runs) -> None:
    run_dir = short_runs["a"]
    for name in TABLES:
        table = pq.read_table(run_dir / f"{name}.parquet")
        assert validate_table(name, table) == []
        assert table.column_names == SCHEMAS[name].names
        assert table.num_rows > 0
    stored = json.loads((run_dir / "static_map.geojson").read_text(encoding="utf-8"))
    source = json.loads((REPO_ROOT / "networks/gyrovia/static_map.geojson").read_text())
    assert stored == source


@pytest.mark.sumo
def test_truth_content_is_consistent(short_runs) -> None:
    run_dir = short_runs["a"]
    truth = pq.read_table(run_dir / "truth_actors.parquet").to_pandas()
    pose = pq.read_table(run_dir / "ego_pose.parquet").to_pandas()
    assert sorted(truth.t_ms.unique()) == list(range(0, 20000, 100))
    # One role / station / attacker flag per actor for the whole run.
    per_actor = truth.groupby("actor_id")[["role", "station_id", "is_attacker", "cls"]].nunique(
        dropna=False
    )
    assert (per_actor <= 1).all().all()
    equipped = truth[truth.role != "none"]
    assert equipped.station_id.notna().all() and truth[truth.role == "none"].station_id.isna().all()
    assert equipped.groupby("station_id").actor_id.nunique().max() == 1
    assert not truth[truth.is_attacker & (truth.role != "cpm_sender")].shape[0]
    # ego_pose: exactly the equipped stations (incl. RSUs), same pose as truth.
    joined = equipped.merge(
        pose, left_on=["t_ms", "station_id"], right_on=["t_ms", "receiver_id"], how="outer"
    )
    assert len(joined) == len(equipped) == len(pose)
    for col in ("x", "y", "heading", "speed", "length", "width"):
        assert np.array_equal(joined[f"{col}_x"].to_numpy(), joined[f"{col}_y"].to_numpy())
    rsu = truth[truth.role == "rsu"]
    assert rsu.actor_id.nunique() == 1 and (rsu.speed == 0).all()
    np.testing.assert_allclose(
        rsu[["x", "y"]].drop_duplicates().to_numpy(), [default("gyrovia").rsu_positions[0]]
    )
    np.testing.assert_allclose(truth.vx, truth.speed * np.cos(truth.heading), atol=1e-9)
    np.testing.assert_allclose(truth.vy, truth.speed * np.sin(truth.heading), atol=1e-9)
    assert ((truth.heading > -math.pi) & (truth.heading <= math.pi)).all()


@pytest.mark.sumo
@pytest.mark.slow
def test_heading_of_vehicles_driving_east_west_and_north() -> None:
    with tempfile.TemporaryDirectory() as work:
        hw = simulate(default("highway", duration_s=10.0), Path(work) / "hw")
        grid = simulate(default("intersection", duration_s=10.0), Path(work) / "grid")
    hw = hw["truth_actors"].to_pandas()
    moving = hw[(hw.speed > 1.0) & (hw.x > 50) & (hw.x < 1950)]
    # Eastbound mainline before the merge (ramp and acceleration lane excluded).
    east = moving[(moving.y < 0) & (moving.y > -9.6) & (moving.x < 850)]
    # Westbound enters at x = 2000; stay clear of the split node at x = 1000.
    west = moving[(moving.y > 4) & (moving.y < 13.6) & (np.abs(moving.x - 1000) > 20)]
    assert len(east) > 50 and len(west) > 50
    assert np.abs(east.heading).max() < 0.01
    assert (math.pi - np.abs(west.heading)).max() < 0.01
    g = grid["truth_actors"].to_pandas()
    g = g[g.cls.isin([3, 4]) & (g.speed > 1.0)]
    far = np.min([np.abs(g.y - j) for j in (80.0, 200.0, 320.0)], axis=0) > 20
    north = g[
        far
        & np.any([(g.x > c) & (g.x < c + 6.4) for c in (80.0, 200.0, 320.0)], axis=0)
        & (g.vy > 0)
    ]
    assert len(north) > 20
    assert np.abs(north.heading - math.pi / 2).max() < 0.01


@pytest.fixture(scope="module")
def matrix_runs(tmp_path_factory) -> dict[tuple[str, int], Path]:
    root = tmp_path_factory.mktemp("matrix")
    return {
        (net, seed): record_truth(default(net, seed=seed), root)
        for net in NETWORKS
        for seed in (1, 2, 3)
    }


@pytest.mark.sumo
@pytest.mark.slow
def test_three_networks_by_three_seeds_run_headless(matrix_runs) -> None:
    for (net, seed), run_dir in matrix_runs.items():
        assert run_dir.name.startswith(f"{net}-") and run_dir.name.endswith(f"-s{seed}")
        truth = pq.read_table(run_dir / "truth_actors.parquet")
        assert validate_table("truth_actors", truth) == []
        assert validate_table("ego_pose", pq.read_table(run_dir / "ego_pose.parquet")) == []
        classes = set(truth["cls"].to_pylist())
        assert {int(ObjectClass.CAR), int(ObjectClass.TRUCK_BUS)} <= classes
        if net != "highway":
            assert {int(ObjectClass.PEDESTRIAN), int(ObjectClass.CYCLIST)} <= classes


@pytest.mark.sumo
@pytest.mark.slow
def test_role_shares_within_five_points_on_three_runs(matrix_runs) -> None:
    cfg = default("intersection")
    frames = [
        pq.read_table(matrix_runs[("intersection", seed)] / "truth_actors.parquet").to_pandas()
        for seed in (1, 2, 3)
    ]
    actors = []
    for frame in frames:
        vehicles = frame[frame.cls.isin([int(ObjectClass.CAR), int(ObjectClass.TRUCK_BUS)])]
        actors.append(vehicles.drop_duplicates("actor_id"))
    pooled = np.concatenate([a.role.to_numpy() for a in actors])
    senders = np.concatenate([a[a.role == "cpm_sender"].is_attacker.to_numpy() for a in actors])
    shares = {
        "cpm_sender": float(np.mean(pooled == "cpm_sender")),
        "cam_only": float(np.mean(pooled == "cam_only")),
        "none": float(np.mean(pooled == "none")),
        "attacker": float(np.mean(senders)),
    }
    print(f"\nrole shares over {len(pooled)} vehicles, {len(senders)} senders: {shares}")
    assert abs(shares["cpm_sender"] - cfg.penetration) <= 0.05
    assert abs(shares["cam_only"] - cfg.cam_only_share) <= 0.05
    assert abs(shares["none"] - (1 - cfg.penetration - cfg.cam_only_share)) <= 0.05
    assert abs(shares["attacker"] - cfg.attacker_share) <= 0.05


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_nominal_run_under_60s(tmp_path) -> None:
    cfg = default("gyrovia")
    assert cfg.duration_s == 120.0
    start = time.perf_counter()
    run_dir = record_truth(cfg, tmp_path)
    elapsed = time.perf_counter() - start
    rows = pq.read_table(run_dir / "truth_actors.parquet").num_rows
    print(f"\ngyrovia 120 s nominal run: {elapsed:.1f} s wall time, {rows} truth rows")
    assert elapsed < 60.0
