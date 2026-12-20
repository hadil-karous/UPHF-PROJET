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
FULL = A.load_attack_config(A.ATTACK_CONFIG_DIR / "attacks_full.yaml")


def table(name: str, rows: list[dict]) -> pa.Table:
    schema = SCHEMAS[name]
    return pa.table({f.name: pa.array([r[f.name] for r in rows], type=f.type) for f in schema},
                    schema=schema)  # fmt: skip


@lru_cache(maxsize=8)
def scene(duration_ms: int = 40_000, attackers=(ATT,)):
    """Two senders transmitting every 200 ms; truck 4 only in every other message.

    Genuine pedestrians have no velocity (null vx, vy, sigma_vx, sigma_vy), vehicles have one.
    The honest sender's first message is empty (sensor information only). Detections give
    visible_frac 1.0 / 0.5 in alternate seconds for object 1, 1.0 for 2, 0.3 for 3 and no
    detection for 4.
    """
    msgs, objs, tracks, truth, sensors, dets = [], [], [], [], [], []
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
            if sid == HON and seq == 0:
                present = {}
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
            for lid, vf in ((1, 1.0 if (t // 1000) % 2 == 0 else 0.5), (2, 1.0), (3, 0.3)):
                dets.append(dict(run_id=RUN, t_ms=t, station_id=sid, det_id=f"d{lid}",
                                 sensor_id="front_radar", x=0.0, y=0.0, cls_reported=CAR,
                                 sigma_x=0.5, sigma_y=0.5, rho_xy=0.0, visible_frac=vf,
                                 source_actor_id=f"actor_{sid}_{lid}"))  # fmt: skip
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
                    "observer_tracks": table("observer_tracks", tracks),
                    "sensor_detections": table("sensor_detections", dets)}  # fmt: skip
    for name, t in (*tx.items(), *truth_tables.items()):
        assert validate_table(name, t) == [], name
    return tx, truth_tables


def config(kind: str, variant: str, **kw) -> A.AttackConfig:
    base = dict(enabled=(kind,), variant_mix={variant: 1.0}, episodes_per_attacker=1,
                episode_duration_s=(10.0, 10.0))  # fmt: skip
    base.update(kw)
    return replace(FULL, **base)


def run(cfg, seed=0, **kw):
    tx, truth = scene(**kw)
    stats: dict = {}
    out, log = A.inject(tx, truth, cfg, np.random.default_rng(seed), lanes=LANES, stats=stats)
    return tx, truth, out, log.to_pylist(), stats


def rows_by_key(t: pa.Table) -> dict[tuple, dict]:
    return {(r["msg_id"], r["local_object_id"]): r for r in t.to_pylist()}


def headers(t: pa.Table) -> dict[str, dict]:
    return {r["msg_id"]: r for r in t.to_pylist()}


KINDS = ("ghost", "pos_offset", "drop", "vel_tamper", "class_flip", "replay")
CASES = [(k, v) for k in KINDS for v in ("naive", "stealthy")]
PAYLOAD = {f.name for f in SCHEMAS["cpm_objects_tx"]} - {"run_id", "msg_id", "local_object_id"}
CHANGEABLE = {
    "pos_offset": {"dx", "dy"},
    "vel_tamper": {"vx", "vy", "dx", "dy"},
    "class_flip": {"cls", "cls_conf", "vx", "vy", "sigma_vx", "sigma_vy", "ax", "ay", "length",
                   "width"},
    "replay": PAYLOAD,
}  # fmt: skip
OPS = {"ghost": {"add"}, "pos_offset": {"modify"}, "drop": {"drop"}, "vel_tamper": {"modify"},
       "class_flip": {"modify"}, "replay": {"add", "drop", "modify"}}  # fmt: skip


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
    for key in before:  # an object disappears only through a logged drop
        assert key in after or edited.get(key, {}).get("op") == "drop"
    for key in after:  # and appears only through a logged add
        assert key in before or edited[key]["op"] == "add"
    for m, h in h1.items():
        assert {k: v for k, v in h.items() if k != "n_objects"} == {
            k: v for k, v in h0[m].items() if k != "n_objects"}
        assert h["n_objects"] == sum(1 for k in after if k[0] == m)
    ops = {e["op"] for e in log}
    assert ops <= OPS[kind] and (kind == "replay" or ops == OPS[kind])
    if kind == "ghost":
        assert all(k not in before for k in edited)
        assert all(e["target_actor_id"] is None for e in log)
    for key, e in edited.items():
        if e["op"] == "modify":
            changed = {c for c in after[key] if after[key][c] != before[key][c]}
            assert changed and changed <= CHANGEABLE[kind], changed
        if e["op"] in ("modify", "drop") and kind != "replay":
            assert e["target_actor_id"] == f"actor_{ATT}_{e['local_object_id']}"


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
            if e["op"] == "drop":
                continue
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
    assert FULL.enabled == KINDS
    assert MVP.episode_duration_s == FULL.episode_duration_s == (5.0, 20.0)
    for bad in ("teleport", "conf_inflation"):  # optional study types are not implemented
        with pytest.raises(ValueError):
            replace(MVP, enabled=(bad,))
    with pytest.raises(ValueError):
        replace(FULL, replay=A.ReplayConfig(delay_s=(1.0, 3.0)))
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


# ---------------------------------------------------------------- drop


def test_naive_drop_removes_the_nearest_object_in_every_window_message() -> None:
    for seed in range(8):
        tx, _, out, log, _ = run(config("drop", "naive"), seed=seed)
        before = rows_by_key(tx["cpm_objects_tx"])
        h = headers(tx["cpm_messages_tx"])
        assert {e["local_object_id"] for e in log} == {3}  # pedestrian at 16.2 m is nearest
        e0 = log[0]
        window = [m for m, hd in h.items() if hd["station_id"] == ATT
                  and e0["t_start_ms"] <= hd["t_gen_ms"] <= e0["t_end_ms"]]  # fmt: skip
        assert [e["msg_id"] for e in log] == [m for m in window if (m, 3) in before]
        after = rows_by_key(out["cpm_objects_tx"])
        assert all((m, 3) not in after for m in window)


def test_stealthy_drop_only_where_the_sender_sees_less_than_70_percent() -> None:
    dropped_lids = set()
    for seed in range(12):
        tx, truth, out, log, _ = run(config("drop", "stealthy"), seed=seed)
        vis = {(r["station_id"], r["t_ms"], r["source_actor_id"]): r["visible_frac"]
               for r in truth["sensor_detections"].to_pylist()}  # fmt: skip
        h = headers(tx["cpm_messages_tx"])
        after = rows_by_key(out["cpm_objects_tx"])
        for e in log:
            t = h[e["msg_id"]]["t_gen_ms"]
            expected = vis.get((ATT, t, e["target_actor_id"]), 0.0)
            assert expected < 0.7 and json.loads(e["params_json"])["visible_frac"] == expected
            dropped_lids.add(e["local_object_id"])
        lid = log[0]["local_object_id"]
        e0 = log[0]
        for m, hd in h.items():  # well-seen reports of the target stay
            t = hd["t_gen_ms"]
            if hd["station_id"] == ATT and e0["t_start_ms"] <= t <= e0["t_end_ms"]:
                if vis.get((ATT, t, f"actor_{ATT}_{lid}"), 0.0) >= 0.7 and (m, lid) in rows_by_key(
                        tx["cpm_objects_tx"]):  # fmt: skip
                    assert (m, lid) in after
    assert dropped_lids <= {1, 3, 4} and 2 not in dropped_lids


# ---------------------------------------------------------------- vel_tamper


def tampered(tx, out, log):
    before, after = rows_by_key(tx["cpm_objects_tx"]), rows_by_key(out["cpm_objects_tx"])
    h = headers(out["cpm_messages_tx"])
    return [(h[e["msg_id"]]["t_gen_ms"], before[k], after[k], json.loads(e["params_json"]))
            for e in log for k in [(e["msg_id"], e["local_object_id"])]]  # fmt: skip


def test_naive_vel_tamper_doubles_or_reverses_velocity_only() -> None:
    modes = set()
    for seed in range(10):
        tx, _, out, log, _ = run(config("vel_tamper", "naive"), seed=seed)
        rows = tampered(tx, out, log)
        mode = {p["mode"] for *_, p in rows}
        assert len(mode) == 1
        factor = 2.0 if mode == {"double"} else -1.0
        modes |= mode
        for _, b, a, _ in rows:
            assert (a["vx"], a["vy"]) == (quantise_velocity(factor * b["vx"]),
                                          quantise_velocity(factor * b["vy"]))  # fmt: skip
            assert (a["dx"], a["dy"]) == (b["dx"], b["dy"])
    assert modes == {"double", "reverse"}


def test_stealthy_vel_tamper_is_bounded_ramped_and_position_consistent() -> None:
    lim, vt = FULL.classes, FULL.vel_tamper
    for seed in range(12):
        tx, _, out, log, _ = run(config("vel_tamper", "stealthy", episode_duration_s=(15.0, 15.0)),
                                 seed=seed)  # fmt: skip
        rows = tampered(tx, out, log)
        assert rows, seed
        cls = rows[0][1]["cls"]
        key = A.CLASS_KEYS[cls]
        bias = rows[0][3]["bias_m_s"]
        assert 1.0 <= bias <= 3.0
        ramp = vt.stealthy_ramp_frac * lim.accel_m_s2[key]
        lid, e0 = log[0]["local_object_id"], log[0]
        genuine = rows_by_key(tx["cpm_objects_tx"])
        t0 = min(hd["t_gen_ms"] for m, hd in headers(tx["cpm_messages_tx"]).items()
                 if hd["station_id"] == ATT and (m, lid) in genuine
                 and e0["t_start_ms"] <= hd["t_gen_ms"] <= e0["t_end_ms"])  # fmt: skip
        u0 = None
        prev = None
        for t, b, a, _ in rows:
            dv = np.array([a["vx"] - b["vx"], a["vy"] - b["vy"]])
            assert math.hypot(a["vx"], a["vy"]) <= lim.speed_m_s[key] + 0.02
            assert np.linalg.norm(dv) <= 3.0 + 0.02
            expected_b, integral = A._bias_offset(bias, ramp, (t - t0) / 1000)
            assert abs(np.linalg.norm(dv) - expected_b) <= 0.02
            if np.linalg.norm(dv) > 0.1:
                u = dv / np.linalg.norm(dv)
                u0 = u if u0 is None else u0
                assert np.dot(u, u0) > 0.999  # fixed direction along the initial motion
                off = math.hypot(a["dx"] - b["dx"], a["dy"] - b["dy"])
                assert abs(off - integral) <= 0.015  # position integrates the false velocity
            if prev is not None:  # the tampering adds at most the ramp acceleration
                dt = (t - prev[0]) / 1000
                assert np.linalg.norm(dv - prev[1]) <= ramp * dt + 0.03
            prev = (t, dv)
        v0 = np.array([rows[0][1]["vx"], rows[0][1]["vy"]])
        assert abs(abs(np.dot(u0, v0 / np.linalg.norm(v0))) - 1.0) < 1e-3


def test_stealthy_bias_never_raises_speed_above_class_bound_or_genuine_speed() -> None:
    u = np.array([1.0, 0.0])
    for v, cap in (((10.0, 0.0), 12.0), ((0.0, 5.0), 6.0), ((-3.0, 0.0), 2.0), ((30.0, 0.0), 30.0)):
        v = np.array(v)
        b = A._bias_room(v, u, max(cap, float(np.hypot(*v))))
        assert b >= 0 and np.hypot(*(v + b * u)) <= max(cap, np.hypot(*v)) + 1e-9
    assert A._bias_room(np.array([10.0, 0.0]), u, 12.0) == pytest.approx(2.0)
    assert A._bias_room(np.array([30.0, 0.0]), u, 30.0) == pytest.approx(0.0)
    assert A._bias_room(np.array([-3.0, 0.0]), u, 3.0) == pytest.approx(6.0)  # through zero


# ---------------------------------------------------------------- class_flip


def test_naive_class_flip_swaps_car_and_pedestrian_and_conforms_null_pattern() -> None:
    seen = set()
    for seed in range(10):
        tx, _, out, log, _ = run(config("class_flip", "naive"), seed=seed)
        for _, b, a, p in tampered(tx, out, log):
            assert {b["cls"], a["cls"]} == {CAR, PED} and (p["from_cls"], p["to_cls"]) == (
                b["cls"], a["cls"])
            assert a["cls_conf"] == b["cls_conf"]
            assert (a["vx"] is None) == (a["cls"] == PED)  # genuine pedestrians carry no velocity
            seen.add((b["cls"], a["cls"]))
    assert seen == {(CAR, PED), (PED, CAR)}


def test_stealthy_class_flip_uses_pedestrian_cyclist_with_plausible_confidence() -> None:
    for seed in range(6):
        tx, _, out, log, _ = run(config("class_flip", "stealthy"), seed=seed)
        confs = {r["cls_conf"] for r in tx["cpm_objects_tx"].to_pylist()}
        rows = tampered(tx, out, log)
        assert rows
        for _, b, a, _ in rows:
            assert (b["cls"], a["cls"]) == (PED, CYC)
            assert a["cls_conf"] in confs
            assert a["vx"] is not None  # no genuine cyclist: the run's dominant pattern applies


# ---------------------------------------------------------------- replay


@pytest.mark.parametrize("variant", ["naive", "stealthy"])
def test_replay_resends_old_object_states_at_their_old_positions(variant: str) -> None:
    for seed in range(6):
        tx, _, out, log, _ = run(config("replay", variant), seed=seed)
        h0 = headers(tx["cpm_messages_tx"])
        before = rows_by_key(tx["cpm_objects_tx"])
        after = rows_by_key(out["cpm_objects_tx"])
        delays = {json.loads(e["params_json"])["delay_ms"] for e in log}
        for m in {e["msg_id"] for e in log}:
            p = [json.loads(e["params_json"]) for e in log if e["msg_id"] == m][0]
            old = p["source_msg_id"]
            assert 2000 <= p["delay_ms"] <= 5000 + 200
            hm, ho = h0[m], h0[old]
            assert hm["t_gen_ms"] - ho["t_gen_ms"] == p["delay_ms"] and ho["station_id"] == ATT
            old_objs = {lid: r for (mm, lid), r in before.items() if mm == old}
            new_objs = {lid: r for (mm, lid), r in after.items() if mm == m}
            assert set(new_objs) == set(old_objs)
            for lid, r in new_objs.items():
                o = old_objs[lid]
                assert abs(hm["ref_x"] + r["dx"] - ho["ref_x"] - o["dx"]) < 0.006
                assert abs(hm["ref_y"] + r["dy"] - ho["ref_y"] - o["dy"]) < 0.006
                assert (r["vx"], r["cls"], r["sigma_x"]) == (o["vx"], o["cls"], o["sigma_x"])
                if variant == "naive":
                    assert (r["t_meas_ms"], r["age_ms"]) == (o["t_meas_ms"], o["age_ms"])
                else:
                    assert r["t_meas_ms"] == hm["t_gen_ms"]
                    assert r["age_ms"] == o["age_ms"] + p["delay_ms"]
        assert len(delays) <= 2  # one delay per episode, up to the 200 ms message spacing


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
    edited = {(e["msg_id"], e["local_object_id"]) for e in log if e["op"] != "drop"}
    for e in log:
        if e["op"] == "drop":
            assert (e["msg_id"], e["local_object_id"]) not in objs or e["attack_type"] == "replay"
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


@pytest.mark.sumo
@pytest.mark.slow
def test_gyrovia_120s_full_attacks(tmp_path) -> None:
    cfg = load_scenario(REPO_ROOT / "configs/scenarios/gyrovia_default.yaml")
    run_dir, summary = A.generate(cfg, load_suite(SENSOR_CONFIG_DIR / "suites.yaml"),
                                  load_tracker_config(), A.load_messages_config(), FULL, tmp_path)
    res = check_attacked_run(run_dir)
    print(json.dumps(summary["attacks"], indent=1))
    assert res["log"]
