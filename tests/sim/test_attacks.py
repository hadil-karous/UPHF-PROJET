"""M1-5 acceptance tests: attack injection on transmitted CPMs (exfmd.sim.attacks)."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from functools import lru_cache

import exfmd.contract.io  # noqa: F401  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from exfmd.contract.enums import ObjectClass
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import quantise_position, quantise_sigma, quantise_velocity
from exfmd.contract.validate import validate_table
from exfmd.sim import attacks as A
from exfmd.sim.scenario import REPO_ROOT, load_scenario
from exfmd.sim.sensors import SENSOR_CONFIG_DIR, load_suite
from exfmd.sim.tracker import load_tracker_config

PED, CYC = int(ObjectClass.PEDESTRIAN), int(ObjectClass.CYCLIST)
CAR, TRUCK = int(ObjectClass.CAR), int(ObjectClass.TRUCK_BUS)
ATT, HON = 100, 200
RUN = "synthetic-00000000-s0"
SENSORS = (("front_radar", 150.0, math.radians(20)), ("front_camera", 70.0, math.radians(60)))
EGO_SPEED = 8.0
LANES = {
    "E": A.Lane("E", np.array([[-200.0, 0.0], [3000.0, 0.0]]), 13.9),
    "W": A.Lane("W", np.array([[3000.0, 3.5], [-200.0, 3.5]]), 13.9),
}
MVP = A.load_attack_config(A.ATTACK_CONFIG_DIR / "attacks_mvp.yaml")


def table(name: str, rows: list[dict]) -> pa.Table:
    schema = SCHEMAS[name]
    return pa.table({f.name: pa.array([r[f.name] for r in rows], type=f.type) for f in schema},
                    schema=schema)  # fmt: skip


@lru_cache(maxsize=8)
def scene(duration_ms: int = 40_000, attackers=(ATT,)):
    """Two senders transmitting every 200 ms; truck 4 only in every other message.

    Genuine pedestrians have no velocity (null vx, vy, sigma_vx, sigma_vy), vehicles have one.
    """
    msgs, objs, tracks, truth, sensors = [], [], [], [], []
    for sid, (x0, y0, speed) in {ATT: (0.0, 0.0, EGO_SPEED), HON: (0.0, 20.0, 0.0)}.items():
        truth.append(dict(run_id=RUN, t_ms=0, actor_id=f"car_{sid}", cls=CAR, x=x0, y=y0,
                          heading=0.0, speed=speed, vx=speed, vy=0.0, ax=0.0, ay=0.0, length=4.5,
                          width=1.8, station_id=sid, role="cpm_sender",
                          is_attacker=sid in attackers))  # fmt: skip
        for sensor_id, rng_m, fov in SENSORS:
            sensors.append(dict(run_id=RUN, station_id=sid, sensor_id=sensor_id,
                                sensor_type=sensor_id, range_m=rng_m, fov_center_rad=0.0,
                                fov_width_rad=fov))  # fmt: skip
        for seq, t in enumerate(range(0, duration_ms + 1, 200)):
            ex, ey = x0 + speed * t / 1000, y0
            ref_x, ref_y = quantise_position(ex + 0.3), quantise_position(ey - 0.2)
            present = {
                1: (ex + 30.0, ey, 8.0, CAR),
                2: (ex + 60.0, 3.5, -10.0, CAR),
                3: (ex + 15.0, ey + 6.0, None, PED),
            }
            if seq % 2:
                present[4] = (ex + 45.0, ey - 3.5, 6.0, TRUCK)
            msg_id = f"{sid}-{seq}"
            msgs.append(dict(run_id=RUN, msg_id=msg_id, station_id=sid, t_gen_ms=t, ref_x=ref_x,
                             ref_y=ref_y, ref_heading=0.0, ref_sigma=0.5, n_objects=len(present),
                             sensor_info_json=None))  # fmt: skip
            for lid, (x, y, vx, cls) in present.items():
                vel = vx is not None
                objs.append(dict(
                    run_id=RUN, msg_id=msg_id, local_object_id=lid, t_meas_ms=t,
                    dx=quantise_position(x - ex), dy=quantise_position(y - ey),
                    vx=quantise_velocity(vx) if vel else None, vy=0.0 if vel else None,
                    sigma_x=quantise_sigma(0.3 + 0.01 * lid),
                    sigma_y=quantise_sigma(0.25 + 0.01 * lid),
                    rho_xy=0.05 * lid,
                    sigma_vx=0.4 if vel else None, sigma_vy=0.35 if vel else None, cls=cls,
                    cls_conf=0.8, ax=None, ay=None, length=None, width=None, age_ms=t + 300,
                ))  # fmt: skip
        for t in range(0, duration_ms + 1, 100):  # observer tracks, incl. unsent IDs 5-9
            for lid in range(1, 10):
                if lid >= 5 and not (lid * 2000 <= t <= lid * 2000 + 1500):
                    continue
                tracks.append(dict(run_id=RUN, t_ms=t, station_id=sid, local_object_id=lid,
                                   x=0.0, y=0.0, vx=None, vy=None, sigma_x=0.5, sigma_y=0.5,
                                   rho_xy=0.0, sigma_vx=None, sigma_vy=None, cls=CAR,
                                   cls_conf=0.8, age_ms=t, source_actor_id=f"actor_{sid}_{lid}"))
    tx = {"cpm_messages_tx": table("cpm_messages_tx", msgs),
          "cpm_objects_tx": table("cpm_objects_tx", objs),
          "sensors": table("sensors", sensors)}  # fmt: skip
    truth_tables = {"truth_actors": table("truth_actors", truth),
                    "observer_tracks": table("observer_tracks", tracks)}  # fmt: skip
    for name, t in (*tx.items(), *truth_tables.items()):
        assert validate_table(name, t) == [], name
    return tx, truth_tables


def config(kind: str, variant: str, **kw) -> A.AttackConfig:
    base = dict(enabled=(kind,), variant_mix={variant: 1.0}, episodes_per_attacker=1,
                episode_duration_s=(10.0, 10.0))  # fmt: skip
    base.update(kw)
    return replace(MVP, **base)


def run(cfg, seed=0, **kw):
    tx, truth = scene(**kw)
    stats: dict = {}
    out, log = A.inject(tx, truth, cfg, np.random.default_rng(seed), lanes=LANES, stats=stats)
    return tx, truth, out, log.to_pylist(), stats


def rows_by_key(t: pa.Table) -> dict[tuple, dict]:
    return {(r["msg_id"], r["local_object_id"]): r for r in t.to_pylist()}


def headers(t: pa.Table) -> dict[str, dict]:
    return {r["msg_id"]: r for r in t.to_pylist()}


CASES = [("ghost", "naive"), ("ghost", "stealthy"), ("pos_offset", "naive"),
         ("pos_offset", "stealthy")]  # fmt: skip


# ---------------------------------------------------------------- scope and invariants


@pytest.mark.parametrize(("kind", "variant"), CASES)
def test_attack_changes_only_its_episode_and_attacker(kind: str, variant: str) -> None:
    tx, _, out, log, stats = run(config(kind, variant))
    assert log, "the episode produced no edit"
    assert stats["episodes"] == 1 and stats["episodes_without_edits"] == 0
    before, after = rows_by_key(tx["cpm_objects_tx"]), rows_by_key(out["cpm_objects_tx"])
    h0, h1 = headers(tx["cpm_messages_tx"]), headers(out["cpm_messages_tx"])
    assert list(h0) == list(h1)  # no message created, deleted or reordered
    edited = {(e["msg_id"], e["local_object_id"]): e for e in log}
    for e in log:
        assert (e["attack_type"], e["variant"]) == (kind, variant)
        assert e["attacker_station_id"] == ATT and h1[e["msg_id"]]["station_id"] == ATT
        assert e["t_start_ms"] <= h1[e["msg_id"]]["t_gen_ms"] <= e["t_end_ms"]
        assert e["t_end_ms"] - e["t_start_ms"] == 10_000
    for key, row in after.items():
        if key not in edited:
            assert before[key] == row
    for key in before:
        assert key in after  # increment A never drops objects
    for m, h in h1.items():
        assert {k: v for k, v in h.items() if k != "n_objects"} == {
            k: v for k, v in h0[m].items() if k != "n_objects"}
        assert h["n_objects"] == sum(1 for k in after if k[0] == m)
    ops = {e["op"] for e in log}
    if kind == "ghost":
        assert ops == {"add"} and all(k not in before for k in edited)
        assert all(e["target_actor_id"] is None for e in log)
    else:
        assert ops == {"modify"}
        for key in edited:
            changed = {c for c in after[key] if after[key][c] != before[key][c]}
            assert changed and changed <= {"dx", "dy"}


@pytest.mark.parametrize(("kind", "variant"), CASES)
def test_null_pattern_and_quantisation_match_genuine_objects(kind: str, variant: str) -> None:
    genuine = {}
    attacked_classes = set()
    for seed in range(12):
        tx, _, out, log, _ = run(config(kind, variant), seed=seed)
        for r in tx["cpm_objects_tx"].to_pylist():
            genuine.setdefault(r["cls"], set()).add(A._pattern(r))
        after = rows_by_key(out["cpm_objects_tx"])
        for e in log:
            row = after[(e["msg_id"], e["local_object_id"])]
            attacked_classes.add(row["cls"])
            expected = genuine.get(row["cls"])
            if expected is not None:
                assert {A._pattern(row)} == expected, row
            else:  # a class absent from genuine traffic uses the run's dominant pattern
                assert A._pattern(row) == (True,) * 4 + (False,) * 4
            for c in ("dx", "dy", "vx", "vy", "sigma_x", "sigma_y", "sigma_vx", "sigma_vy"):
                if row[c] is not None:
                    assert abs(row[c] * 100 - round(row[c] * 100)) < 1e-6, (c, row[c])
    assert all(len(p) == 1 for p in genuine.values())
    if (kind, variant) == ("ghost", "naive"):
        assert PED in attacked_classes  # the velocity-less pattern was exercised


def test_message_size_stays_within_genuine_range() -> None:
    for kind, variant in CASES:
        tx, _, out, log, stats = run(config(kind, variant, episode_duration_s=(30.0, 30.0)))
        n0 = tx["cpm_messages_tx"]["n_objects"].to_pylist()
        n1 = out["cpm_messages_tx"]["n_objects"].to_pylist()
        assert max(n1) <= max(n0) == stats["n_objects_max_genuine"] == 4
        assert min(n1) >= min(n0)
        if kind == "ghost":
            before = headers(tx["cpm_messages_tx"])
            assert all(before[e["msg_id"]]["n_objects"] < 4 for e in log)


def test_no_attacker_or_no_episode_gives_an_empty_log_and_unchanged_tables() -> None:
    for cfg, attackers in ((MVP, ()), (replace(MVP, episodes_per_attacker=0), (ATT,))):
        tx, truth = scene(attackers=attackers)
        out, log = A.inject(tx, truth, cfg, np.random.default_rng(0), lanes=LANES)
        assert log.num_rows == 0 and log.schema == SCHEMAS["injection_log"]
        assert validate_table("injection_log", log) == []
        for name in tx:
            assert out[name].equals(tx[name])


def test_injection_log_validates_and_is_deterministic() -> None:
    cfg = replace(MVP, episode_duration_s=(5.0, 8.0))
    tx, truth = scene(attackers=(ATT, HON))
    outs = [A.inject(tx, truth, cfg, np.random.default_rng(s), lanes=LANES) for s in (3, 3, 4)]
    (o1, l1), (o2, l2), (_, l3) = outs
    assert validate_table("injection_log", l1) == [] and l1.num_rows > 0
    assert l1.equals(l2) and all(o1[n].equals(o2[n]) for n in o1)
    assert not l1.equals(l3)
    ids = l1["edit_id"].to_pylist()
    assert len(set(ids)) == len(ids)
    for e in l1.to_pylist():
        assert e["edit_id"].startswith(e["episode_id"] + "-")
        assert e["episode_id"].startswith(f"{e['attacker_station_id']}-e")
        assert isinstance(json.loads(e["params_json"]), dict)


# ---------------------------------------------------------------- scheduling


def test_schedule_respects_window_duration_gap_and_count() -> None:
    cfg = replace(MVP, episodes_per_attacker=3, episode_duration_s=(5.0, 20.0), min_gap_s=5.0)
    gen = np.random.default_rng(7)
    windows = {int(s): (int(a) * 100, int(a) * 100 + int(w) * 100)
               for s, a, w in zip(range(1, 301), gen.integers(0, 600, 300),
                                  gen.integers(0, 900, 300), strict=True)}  # fmt: skip
    episodes, skipped = A.schedule_episodes(windows, cfg, np.random.default_rng(1))
    assert len(episodes) + skipped == 3 * len(windows) and skipped > 0 and episodes
    by_station: dict[int, list] = {}
    for e in episodes:
        w0, w1 = windows[e.station_id]
        assert w0 <= e.t_start_ms <= w1 - 2000 and e.t_start_ms % 100 == 0
        assert 5000 <= e.t_end_ms - e.t_start_ms <= 20000 and e.t_end_ms % 100 == 0
        by_station.setdefault(e.station_id, []).append(e)
    for eps in by_station.values():
        eps.sort(key=lambda e: e.t_start_ms)
        assert [e.episode_id for e in eps] == [f"{eps[0].station_id}-e{i}" for i in range(len(eps))]
        for a, b in zip(eps, eps[1:], strict=False):
            assert b.t_start_ms - a.t_end_ms > 5000
    again, _ = A.schedule_episodes(windows, cfg, np.random.default_rng(1))
    assert again == episodes
    starts = np.array([e.t_start_ms - windows[e.station_id][0] for e in episodes], float)
    spans = np.array([windows[e.station_id][1] - 2000 - windows[e.station_id][0]
                      for e in episodes], float)  # fmt: skip
    rel = starts[spans > 0] / spans[spans > 0]
    assert 0.4 < rel.mean() < 0.6  # first-episode onsets are uniform over the window


def test_config_files_load_and_unimplemented_types_are_rejected() -> None:
    assert MVP.enabled == ("ghost", "pos_offset")
    assert MVP.episode_duration_s == (5.0, 20.0)
    with pytest.raises(ValueError):
        replace(MVP, enabled=("teleport",))
    with pytest.raises(ValueError):
        replace(MVP, variant_mix={"naive": 0.0})


# ---------------------------------------------------------------- ghosts


def ghost_rows(out, log):
    after = rows_by_key(out["cpm_objects_tx"])
    h = headers(out["cpm_messages_tx"])
    rows = []
    for e in log:
        r = after[(e["msg_id"], e["local_object_id"])]
        m = h[e["msg_id"]]
        rows.append({**r, "t": m["t_gen_ms"], "x": m["ref_x"] + r["dx"], "y": m["ref_y"] + r["dy"],
                     "ref": (m["ref_x"], m["ref_y"], m["ref_heading"]), "params":
                     json.loads(e["params_json"]), "episode": e["episode_id"]})  # fmt: skip
    return rows


def test_naive_ghost_appears_ahead_in_fov_with_up_to_1_5x_class_speed() -> None:
    speeds = []
    for seed in range(20):
        tx, _, out, log, _ = run(config("ghost", "naive"), seed=seed)
        rows = ghost_rows(out, log)
        assert len({r["local_object_id"] for r in rows}) == 1 and len({r["cls"] for r in rows}) == 1
        first = rows[0]
        rx, ry, _ = first["ref"]
        rng_m = math.hypot(first["x"] - rx, first["y"] - ry)
        assert 10.0 - 0.05 <= rng_m <= 60.0 + 0.05
        assert A._in_fov([dict(range_m=r, fov_center_rad=0.0, fov_width_rad=w)
                          for _, r, w in SENSORS], first["ref"], (first["x"], first["y"]), -0.05)
        cap = 1.5 * MVP.classes.speed_m_s[A.CLASS_KEYS[first["cls"]]]
        for r in rows:
            if r["vx"] is not None:
                speeds.append(math.hypot(r["vx"], r["vy"]) / cap)
                assert math.hypot(r["vx"], r["vy"]) <= cap + 0.02
        # included in every attacker message of its episode that had room for it
        before = headers(tx["cpm_messages_tx"])
        e = log[0]
        room = [m for m, h in before.items() if h["station_id"] == ATT and h["n_objects"] < 4
                and first["t"] <= h["t_gen_ms"] <= e["t_end_ms"]]  # fmt: skip
        assert [r["msg_id"] for r in rows] == room
    assert max(speeds) > 0.9  # speeds spread up to the 1.5x cap


def test_stealthy_ghost_is_born_at_fov_edge_on_a_lane_within_class_bounds() -> None:
    lim = MVP.classes
    for seed in range(15):
        tx, _, out, log, _ = run(config("ghost", "stealthy"), seed=seed)
        rows = ghost_rows(out, log)
        assert len(rows) >= 3, seed
        first = rows[0]
        rx, ry, rh = first["ref"]
        r = math.hypot(first["x"] - rx, first["y"] - ry)
        b = abs(math.atan2(first["y"] - ry, first["x"] - rx) - rh)
        at_edge = [(r >= rng_m - 10.0 - 0.05 and b <= fov / 2 + 1e-3)
                   or (r <= rng_m and fov / 2 - math.radians(5) - 1e-3 <= b <= fov / 2 + 1e-3)
                   for _, rng_m, fov in SENSORS]  # fmt: skip
        assert any(at_edge), (r, math.degrees(b))
        key = A.CLASS_KEYS[first["cls"]]
        assert first["cls"] in (CAR, TRUCK)
        vmax = min(lim.speed_m_s[key], 13.9)
        for a, c in zip(rows, rows[1:], strict=False):
            dt = (c["t"] - a["t"]) / 1000
            assert min(abs(c["y"] - 3.5), abs(c["y"])) < 0.05  # on a lane centreline
            sa, sc_ = math.hypot(a["vx"], a["vy"]), math.hypot(c["vx"], c["vy"])
            assert sc_ <= vmax + 0.02
            assert abs(sc_ - sa) <= lim.accel_m_s2[key] * dt + 0.02
            dv = math.hypot(c["vx"] - a["vx"], c["vy"] - a["vy"])
            assert dv <= math.hypot(lim.accel_m_s2[key], lim.lat_accel_m_s2) * dt + 0.02
            # position consistent with the transmitted velocity (no teleport)
            mean_v = (np.array([a["vx"], a["vy"]]) + np.array([c["vx"], c["vy"]])) / 2
            moved = np.array([c["x"] - a["x"], c["y"] - a["y"]])
            assert np.linalg.norm(moved - mean_v * dt) <= 0.5 * lim.accel_m_s2[key] * dt**2 + 0.05
        sig = {(o["sigma_x"], o["sigma_y"], o["rho_xy"]) for o in tx["cpm_objects_tx"].to_pylist()
               if o["cls"] == first["cls"]}  # fmt: skip
        if sig:  # copied from one genuine object of the class
            assert len({(r["sigma_x"], r["sigma_y"], r["rho_xy"]) for r in rows}) == 1
            assert (first["sigma_x"], first["sigma_y"], first["rho_xy"]) in sig


def test_stealthy_ghost_follows_etsi_inclusion_and_naive_does_not() -> None:
    n_stealthy = n_naive = 0
    for seed in range(10):
        _, _, out, log, _ = run(config("ghost", "stealthy"), seed=seed)
        rows = ghost_rows(out, log)
        gaps = np.diff([r["t"] for r in rows])
        # A due ghost is skipped only in a full message (n_objects at the genuine maximum, every
        # other 200 ms message here), so it waits at most one more message period.
        assert (gaps >= 100).all() and (gaps <= 1000 + 200).all()
        for a, c in zip(rows, rows[1:], strict=False):
            moved = math.hypot(c["x"] - a["x"], c["y"] - a["y"])
            sa, sc_ = math.hypot(a["vx"], a["vy"]), math.hypot(c["vx"], c["vy"])
            turn = abs(math.degrees(math.atan2(c["vy"], c["vx"]) - math.atan2(a["vy"], a["vx"])))
            fired = (moved > 4.0 - 0.03 or abs(sc_ - sa) > 0.5 - 0.02 or turn > 4.0 - 0.1
                     or c["t"] - a["t"] >= 1000)  # fmt: skip
            assert fired, (seed, a["t"], c["t"], moved, sc_ - sa, turn)
        n_stealthy += len(log)
        n_naive += len(run(config("ghost", "naive"), seed=seed)[3])
    # The naive ghost rides in every message with room; the stealthy one only when due.
    assert n_naive > n_stealthy


@pytest.mark.parametrize("variant", ["naive", "stealthy"])
def test_ghost_ids_never_collide_with_real_tracks_within_2_s(variant: str) -> None:
    for seed in range(15):
        _, truth, out, log, _ = run(config("ghost", variant), seed=seed)
        busy: dict[int, list[int]] = {}
        for r in truth["observer_tracks"].to_pylist():
            if r["station_id"] == ATT:
                busy.setdefault(r["local_object_id"], []).append(r["t_ms"])
        h = headers(out["cpm_messages_tx"])
        for e in log:
            t = h[e["msg_id"]]["t_gen_ms"]
            clash = [x for x in busy.get(e["local_object_id"], []) if abs(x - t) <= A.ID_GUARD_MS]
            assert not clash, (seed, e)


def test_stealthy_ghost_dynamics_on_real_network_lanes() -> None:
    """Paths on all three networks stay within speed and acceleration bounds (sumolib only)."""
    g, lim = MVP.ghost, MVP.classes
    for net in ("gyrovia", "intersection", "highway"):
        lanes = A.load_lanes(str(REPO_ROOT / "networks" / net / f"{net}.net.xml"))
        index = A._lane_index(lanes)
        gen = np.random.default_rng(0)
        for _ in range(60):
            c = int(gen.integers(len(index.pts)))
            for key in ("car", "truck_bus"):
                vmax, a = lim.speed_m_s[key], lim.accel_m_s2[key]
                path = A._build_path(lanes, index.lane[c], float(index.s[c]), 400.0, vmax,
                                     lim.lat_accel_m_s2, 0.6 * a, gen)  # fmt: skip
                if path is None:
                    continue
                xy, v, speed = A._drive(path, 200, g, vmax, a, gen)
                if len(v) < 2:
                    continue
                v, speed = np.array(v), np.array(speed)
                lane_max = max(lane.speed for lane in lanes.values())
                assert speed.max() <= min(vmax, lane_max) + 1e-9
                assert np.abs(np.diff(speed)).max() / 0.1 <= a + 1e-9
                total = np.hypot(*np.diff(v, axis=0).T).max() / 0.1
                assert total <= math.hypot(a, lim.lat_accel_m_s2), (net, key, total)


# ---------------------------------------------------------------- pos_offset


def offsets(tx, out, log):
    before, after = rows_by_key(tx["cpm_objects_tx"]), rows_by_key(out["cpm_objects_tx"])
    h = headers(out["cpm_messages_tx"])
    res = []
    for e in log:
        k = (e["msg_id"], e["local_object_id"])
        ox, oy = after[k]["dx"] - before[k]["dx"], after[k]["dy"] - before[k]["dy"]
        res.append((h[e["msg_id"]]["t_gen_ms"], ox, oy, json.loads(e["params_json"]), e))
    return res


def test_naive_offset_is_constant_between_10_and_50_m_on_one_real_object() -> None:
    for seed in range(15):
        tx, truth, out, log, _ = run(config("pos_offset", "naive"), seed=seed)
        res = offsets(tx, out, log)
        assert len({e["local_object_id"] for *_, e in res}) == 1
        mags = {round(math.hypot(ox, oy), 2) for _, ox, oy, _, _ in res}
        assert max(mags) - min(mags) <= 0.015 and 10.0 - 0.01 <= min(mags) <= 50.0 + 0.01
        for _, ox, oy, p, e in res:
            assert abs(p["offset_x_m"] - ox) < 1e-6 and abs(p["offset_y_m"] - oy) < 1e-6
            lid = e["local_object_id"]
            assert e["target_actor_id"] == f"actor_{ATT}_{lid}"


def test_stealthy_offset_drifts_at_0_2_to_1_m_s_up_to_5_m() -> None:
    saw_cap = False
    for seed in range(15):
        tx, _, out, log, _ = run(config("pos_offset", "stealthy", episode_duration_s=(15.0, 15.0)),
                                 seed=seed)  # fmt: skip
        res = offsets(tx, out, log)
        rate = res[0][3]["rate_m_s"]
        assert 0.2 <= rate <= 1.0
        h = headers(out["cpm_messages_tx"])
        lid = res[0][4]["local_object_id"]
        genuine = rows_by_key(tx["cpm_objects_tx"])
        t_first = min(m["t_gen_ms"] for m in h.values() if m["station_id"] == ATT
                      and (m["msg_id"], lid) in genuine
                      and m["t_gen_ms"] >= res[0][4]["t_start_ms"])  # fmt: skip
        for t, ox, oy, _, _ in res:
            mag = math.hypot(ox, oy)
            assert mag <= 5.0 + 0.015
            assert abs(mag - min(rate * (t - t_first) / 1000, 5.0)) <= 0.015
            saw_cap |= mag > 4.98
        directions = {round(math.atan2(oy, ox), 1)
                      for _, ox, oy, _, _ in res if math.hypot(ox, oy) > 1}  # fmt: skip
        assert len(directions) <= 2  # one fixed drift direction (rounding)
    assert saw_cap


# ---------------------------------------------------------------- pipeline (SUMO)


def check_attacked_run(run_dir) -> dict:
    t = {name: pq.read_table(run_dir / f"{name}.parquet") for name in
         ("cpm_messages_tx", "cpm_objects_tx", "injection_log", "observer_tracks", "truth_actors")}
    for name, tab in t.items():
        assert validate_table(name, tab) == [], name
    log = t["injection_log"].to_pylist()
    attackers = {r["station_id"] for r in t["truth_actors"].to_pylist() if r["is_attacker"]}
    h = headers(t["cpm_messages_tx"])
    objs = rows_by_key(t["cpm_objects_tx"])
    for e in log:
        assert e["attacker_station_id"] in attackers
        assert h[e["msg_id"]]["station_id"] == e["attacker_station_id"]
        assert e["t_start_ms"] <= h[e["msg_id"]]["t_gen_ms"] <= e["t_end_ms"]
    patterns: dict[int, set] = {}
    edited = {(e["msg_id"], e["local_object_id"]) for e in log}
    for k, r in objs.items():
        if k not in edited:
            patterns.setdefault(r["cls"], set()).add(A._pattern(r))
    for k in edited:
        r = objs[k]
        if r["cls"] in patterns and len(patterns[r["cls"]]) == 1:
            assert {A._pattern(r)} == patterns[r["cls"]]
    counts = dict.fromkeys(h, 0)
    for m, _lid in objs:
        counts[m] += 1
    assert all(counts[m] == hd["n_objects"] for m, hd in h.items())
    return {"log": log, "tables": t}


def short_run():
    cfg = replace(load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml"),
                  duration_s=12.0, warmup_s=10.0, attacker_share=0.5)  # fmt: skip
    acfg = replace(MVP, episode_duration_s=(3.0, 6.0), min_gap_s=1.0)
    suite = load_suite(SENSOR_CONFIG_DIR / "suites.yaml")
    return cfg, suite, load_tracker_config(), A.load_messages_config(), acfg


@pytest.mark.sumo
def test_generate_with_attacks_writes_a_valid_run(tmp_path) -> None:
    run_dir, summary = A.generate(*short_run(), tmp_path / "a")
    res = check_attacked_run(run_dir)
    assert res["log"], summary["attacks"]
    assert summary["run_id"] != summary["honest_run_id"]


@pytest.mark.sumo
@pytest.mark.slow
def test_generate_with_attacks_is_byte_identical(tmp_path) -> None:
    run_a, _ = A.generate(*short_run(), tmp_path / "a")
    run_b, _ = A.generate(*short_run(), tmp_path / "b")
    for name in ("cpm_messages_tx", "cpm_objects_tx", "injection_log", "cams_tx"):
        assert (run_a / f"{name}.parquet").read_bytes() == (run_b / f"{name}.parquet").read_bytes()


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_mvp_attacks(tmp_path) -> None:
    cfg = load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml")
    run_dir, summary = A.generate(cfg, load_suite(SENSOR_CONFIG_DIR / "suites.yaml"),
                                  load_tracker_config(), A.load_messages_config(), MVP, tmp_path)
    res = check_attacked_run(run_dir)
    print(json.dumps(summary["attacks"], indent=1))
    assert res["log"]
    # ghosts: unique IDs vs the sender's tracks within 2 s; stealthy ghosts within class bounds
    tracks = res["tables"]["observer_tracks"].to_pylist()
    busy: dict[tuple[int, int], list[int]] = {}
    for r in tracks:
        busy.setdefault((r["station_id"], r["local_object_id"]), []).append(r["t_ms"])
    h = headers(res["tables"]["cpm_messages_tx"])
    for e in res["log"]:
        if e["op"] == "add":
            t = h[e["msg_id"]]["t_gen_ms"]
            ts = busy.get((e["attacker_station_id"], e["local_object_id"]), [])
            assert all(abs(x - t) > A.ID_GUARD_MS for x in ts)
