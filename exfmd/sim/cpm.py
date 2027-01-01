"""CPM generation following ETSI TS 103 324 V2.1.1 (Member 1, task M1-4).

Pure functions over contract tables; configuration in configs/channel/messages.yaml.

    python -m exfmd.sim.cpm --config configs/scenarios/gyrovia_default.yaml \
        --out datasets/dev/messages/

Senders: every cpm_sender and rsu station that has sensors. Each sender is checked on every
truth step (T_GenCpmMin = 100 ms). Its confirmed tracks at that step (observer_tracks) are
candidate perceived objects.

Object inclusion (Annex F, ObjectInclusionConfig 1), with values from the track:
- vehicle (every class except pedestrian and cyclist): new, or since its last inclusion the
  position moved more than 4 m, the ground speed changed more than 0.5 m/s, the velocity
  orientation changed more than 4 deg, or 1000 ms or more elapsed;
- VRU (pedestrian, cyclist): new; and every VRU is included when any VRU present has not
  been included for 500 ms or more.
A track is new when its local_object_id was not present at the sender's previous step or its
age_ms went down (the tracker reuses IDs after deletion).

A CPM is generated when at least one object is due or the sensor information is due. The
sensor information (sensor_info_json) is due on a sender's first check and then every
sensor_info_period_ms (1000 ms), so a sender transmits at least every T_GenCpmMax = 1000 ms.

Header: msg_id = f"{station_id}-{seq}" with a per-sender counter from 0; t_gen_ms = step time;
ref_x, ref_y = true position + localisation bias (exfmd.sim.cam), ref_heading = true heading,
ref_sigma = declared localisation sigma.
Objects: dx = x_track - x_true_ego, dy likewise, so ref + d reproduces the track position plus
the sender's localisation bias. t_meas_ms = the step time (observer_tracks gives the state at
that time; it carries no separate update time). Velocities, sigmas and rho come from the track;
ax, ay, length, width are null (the tracker estimates none of them). Positions, velocities and
sigmas use the contract grids.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

import exfmd.contract.io as contract_io  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa

from exfmd.contract.config import config_hash
from exfmd.contract.enums import ObjectClass, StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import (
    quantise_heading,
    quantise_position,
    quantise_sigma,
    quantise_velocity,
    wrap_angle,
)
from exfmd.contract.validate import validate_table
from exfmd.sim.cam import (
    CpmConfig,
    MessagesConfig,
    StationPoses,
    build_cams,
    load_messages_config,
    messages_rng,
    station_poses,
)
from exfmd.sim.scenario import ScenarioConfig, load_scenario
from exfmd.sim.sensors import (
    SENSOR_CONFIG_DIR,
    SensorSuite,
    load_suite,
    load_suite_with,
    sense,
    sensing_rng,
)
from exfmd.sim.tracker import TRACKER_CONFIG, TrackerConfig, load_tracker_config, track

VRU_CLASSES = frozenset({int(ObjectClass.PEDESTRIAN), int(ObjectClass.CYCLIST)})
SENDER_ROLES = (StationRole.CPM_SENDER, StationRole.RSU)
# Inclusion reasons, in the order they are attributed (first match wins).
VEHICLE_RULES = ("new", "position", "speed", "heading", "time")
VRU_RULES = ("vru_new", "vru_group")


@dataclass
class _Included:
    """Track state at its last inclusion, plus bookkeeping for new-track detection."""

    t: int
    x: float
    y: float
    speed: float | None
    heading: float | None
    last_seen: int
    age_ms: int


def _speed_heading(vx, vy) -> tuple[float | None, float | None]:
    if vx is None or vy is None:
        return None, None
    return math.hypot(vx, vy), math.atan2(vy, vx)


def vehicle_reason(state: _Included | None, t: int, obj: dict, cfg: CpmConfig) -> str | None:
    """Reason a vehicle is due, or None. state is its last inclusion (None if new)."""
    if state is None:
        return "new"
    if math.hypot(obj["x"] - state.x, obj["y"] - state.y) > cfg.vehicle_position_m:
        return "position"
    speed, heading = _speed_heading(obj["vx"], obj["vy"])
    if speed is not None and state.speed is not None:
        if abs(speed - state.speed) > cfg.vehicle_speed_m_s:
            return "speed"
        if abs(math.degrees(wrap_angle(heading - state.heading))) > cfg.vehicle_heading_deg:
            return "heading"
    if t - state.t >= cfg.vehicle_max_age_ms:
        return "time"
    return None


def select_objects(
    states: dict[int, _Included], t: int, prev_t: int | None, objs: dict[int, dict], cfg
) -> dict[int, str]:
    """Inclusion decision for one sender at one check. Returns {local_object_id: reason}.

    `states` holds the sender's per-track inclusion state; tracks that are new (absent at
    prev_t, or whose age went down) are treated as never included.
    """
    known: dict[int, _Included | None] = {}
    for lid, obj in objs.items():
        st = states.get(lid)
        if st is None or st.last_seen != prev_t or obj["age_ms"] < st.age_ms:
            st = None
        known[lid] = st
    due: dict[int, str] = {}
    vrus = [lid for lid, obj in objs.items() if obj["cls"] in VRU_CLASSES]
    group = any(known[lid] is not None and t - known[lid].t >= cfg.vru_group_ms for lid in vrus)
    for lid, obj in objs.items():
        if obj["cls"] in VRU_CLASSES:
            if known[lid] is None:
                due[lid] = "vru_new"
            elif group:
                due[lid] = "vru_group"
        else:
            reason = vehicle_reason(known[lid], t, obj, cfg)
            if reason is not None:
                due[lid] = reason
    # Bookkeeping: drop vanished tracks, reset new ones, mark all present ones as seen.
    for lid in list(states):
        if lid not in objs:
            del states[lid]
    for lid, obj in objs.items():
        st = known[lid]
        if lid in due:
            speed, heading = _speed_heading(obj["vx"], obj["vy"])
            st = _Included(t, obj["x"], obj["y"], speed, heading, t, obj["age_ms"])
        elif st is None:
            continue  # unreachable: a new track is always due
        st.last_seen, st.age_ms = t, obj["age_ms"]
        states[lid] = st
    return due


def _sensor_info(sensors: pa.Table) -> dict[int, str]:
    out: dict[int, list] = defaultdict(list)
    for row in sensors.to_pylist():
        out[int(row["station_id"])].append(
            {
                k: row[k]
                for k in ("sensor_id", "sensor_type", "range_m", "fov_center_rad", "fov_width_rad")
            }  # fmt: skip
        )
    return {s: json.dumps(v, separators=(",", ":")) for s, v in out.items()}


def _tracks_by_station(observer_tracks: pa.Table) -> dict[int, dict[int, dict[int, dict]]]:
    """station -> t_ms -> local_object_id -> track row (dict)."""
    out: dict = defaultdict(lambda: defaultdict(dict))
    for row in observer_tracks.to_pylist():
        out[row["station_id"]][row["t_ms"]][row["local_object_id"]] = row
    return out


def build_cpms(
    run_id: str,
    observer_tracks: pa.Table,
    poses: StationPoses,
    sensors: pa.Table,
    cfg: MessagesConfig,
) -> tuple[dict[str, pa.Table], dict]:
    """cpm_messages_tx and cpm_objects_tx for every sender, plus generation statistics."""
    info = _sensor_info(sensors)
    tracks = _tracks_by_station(observer_tracks)
    ref_sigma = quantise_sigma(cfg.localisation.loc_sigma_m)
    c = cfg.cpm
    msgs: dict[str, list] = {f.name: [] for f in SCHEMAS["cpm_messages_tx"]}
    objs: dict[str, list] = {f.name: [] for f in SCHEMAS["cpm_objects_tx"]}
    reasons: Counter = Counter()
    per_sender: dict[int, dict] = {}
    for sid in sorted(poses.pose):
        if poses.role[sid] not in SENDER_ROLES or sid not in info:
            continue
        p = poses.pose[sid]
        states: dict[int, _Included] = {}
        seq, last_msg, last_info, prev_t = 0, None, None, None
        for k, t in enumerate(p["t"].tolist()):
            candidates = tracks[sid].get(t, {})
            if last_msg is not None and t - last_msg < c.t_gen_cpm_min_ms:
                prev_t = t
                for lid, obj in candidates.items():  # keep new-track detection current
                    if lid in states:
                        states[lid].last_seen, states[lid].age_ms = t, obj["age_ms"]
                continue
            due = select_objects(states, t, prev_t, candidates, c)
            prev_t = t
            info_due = last_info is None or t - last_info >= c.sensor_info_period_ms
            if not due and not info_due:
                continue
            msg_id = f"{sid}-{seq}"
            seq += 1
            last_msg = t
            if info_due:
                last_info = t
            tx, ty = float(p["x"][k]), float(p["y"][k])
            msgs["run_id"].append(run_id)
            msgs["msg_id"].append(msg_id)
            msgs["station_id"].append(sid)
            msgs["t_gen_ms"].append(int(t))
            msgs["ref_x"].append(quantise_position(tx + float(p["bx"][k])))
            msgs["ref_y"].append(quantise_position(ty + float(p["by"][k])))
            msgs["ref_heading"].append(quantise_heading(float(p["heading"][k])))
            msgs["ref_sigma"].append(ref_sigma)
            msgs["n_objects"].append(len(due))
            msgs["sensor_info_json"].append(info[sid] if info_due else None)
            for lid in sorted(due):
                reasons[due[lid]] += 1
                _append_object(objs, run_id, msg_id, t, tx, ty, candidates[lid])
        n_steps = len(p["t"])
        per_sender[sid] = {"role": poses.role[sid], "messages": seq, "steps": n_steps}
    tables = {
        "cpm_messages_tx": pa.table(msgs, schema=SCHEMAS["cpm_messages_tx"]),
        "cpm_objects_tx": pa.table(objs, schema=SCHEMAS["cpm_objects_tx"]),
    }
    for name, table in tables.items():
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    return tables, _statistics(tables, per_sender, reasons)


def _q(value, fn):
    return None if value is None else fn(float(value))


def _append_object(objs, run_id, msg_id, t, tx, ty, row) -> None:
    objs["run_id"].append(run_id)
    objs["msg_id"].append(msg_id)
    objs["local_object_id"].append(row["local_object_id"])
    objs["t_meas_ms"].append(int(t))
    objs["dx"].append(quantise_position(row["x"] - tx))
    objs["dy"].append(quantise_position(row["y"] - ty))
    objs["vx"].append(_q(row["vx"], quantise_velocity))
    objs["vy"].append(_q(row["vy"], quantise_velocity))
    objs["sigma_x"].append(quantise_sigma(row["sigma_x"]))
    objs["sigma_y"].append(quantise_sigma(row["sigma_y"]))
    objs["rho_xy"].append(float(row["rho_xy"]))
    objs["sigma_vx"].append(_q(row["sigma_vx"], quantise_sigma))
    objs["sigma_vy"].append(_q(row["sigma_vy"], quantise_sigma))
    objs["cls"].append(row["cls"])
    objs["cls_conf"].append(float(row["cls_conf"]))
    for name in ("ax", "ay", "length", "width"):
        objs[name].append(None)
    objs["age_ms"].append(row["age_ms"])


def _statistics(tables: dict[str, pa.Table], per_sender: dict[int, dict], reasons: Counter):
    msgs = tables["cpm_messages_tx"]
    n_obj = np.asarray(msgs["n_objects"].to_pylist(), dtype=float)
    by_role: dict[str, list[float]] = defaultdict(list)
    for s in per_sender.values():
        if s["steps"]:
            by_role[s["role"]].append(s["messages"] / (s["steps"] * 0.1))
    total = sum(reasons.values())
    with_obj = n_obj[n_obj > 0]
    return {
        "cpm_senders": len(per_sender),
        "cpm_messages": int(msgs.num_rows),
        "cpm_objects": int(tables["cpm_objects_tx"].num_rows),
        "messages_per_s_per_sender": {
            role: {
                "mean": float(np.mean(v)),
                "min": float(np.min(v)),
                "max": float(np.max(v)),
                "senders": len(v),
            }  # fmt: skip
            for role, v in sorted(by_role.items())
        },
        "objects_per_message": {
            "mean": float(n_obj.mean()) if len(n_obj) else 0.0,
            "max": int(n_obj.max()) if len(n_obj) else 0,
            "mean_nonempty": float(with_obj.mean()) if len(with_obj) else 0.0,
            "empty_share": float((n_obj == 0).mean()) if len(n_obj) else 0.0,
        },
        "inclusion_share": {r: reasons[r] / total for r in (*VEHICLE_RULES, *VRU_RULES)}
        if total
        else {},
        "inclusion_counts": {r: reasons[r] for r in (*VEHICLE_RULES, *VRU_RULES)},
    }


def build_messages(
    observer_tracks: pa.Table,
    truth: pa.Table,
    sensors: pa.Table,
    cfg: MessagesConfig,
    rng: np.random.Generator,
) -> tuple[dict[str, pa.Table], dict]:
    """cpm_messages_tx, cpm_objects_tx and cams_tx for one run, plus statistics."""
    run_ids = set(truth["run_id"].unique().to_pylist())
    if len(run_ids) != 1:
        raise ValueError("truth_actors must contain exactly one run")
    run_id = run_ids.pop()
    poses = station_poses(truth, cfg.localisation, rng)
    tables, stats = build_cpms(run_id, observer_tracks, poses, sensors, cfg)
    tables["cams_tx"] = build_cams(run_id, poses, cfg.cam, cfg.localisation)
    n_cam = sum(1 for r in poses.role.values() if r != StationRole.RSU)
    steps = sum(len(p["t"]) for s, p in poses.pose.items() if poses.role[s] != StationRole.RSU)
    stats["cams"] = tables["cams_tx"].num_rows
    stats["cam_stations"] = n_cam
    stats["cams_per_s_per_station"] = tables["cams_tx"].num_rows / (steps * 0.1) if steps else 0.0
    return tables, stats


# --------------------------------------------------------------------- pipeline


def run_id_for(cfg: ScenarioConfig, suite: SensorSuite, tcfg: TrackerConfig, mcfg) -> str:
    digest = config_hash({"scenario": cfg, "suite": suite.config, "types": suite.types,
                          "tracker": tcfg, "messages": mcfg})  # fmt: skip
    return f"{cfg.network}-{digest[:8]}-s{cfg.seed}"


def generate(
    cfg: ScenarioConfig,
    suite: SensorSuite,
    tcfg: TrackerConfig,
    mcfg: MessagesConfig,
    out_dir: str | Path,
) -> tuple[Path, dict]:
    """Truth, sensing, tracking and messages for one run, under <out_dir>/runs/<run_id>/."""
    from exfmd.sim import truth as truth_mod

    timings: dict[str, float] = {}
    run_id = run_id_for(cfg, suite, tcfg, mcfg)
    static_map = json.loads(cfg.static_map_file.read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="exfmd-demand-") as work:
        tables = truth_mod.simulate(cfg, Path(work))
    timings["truth"] = time.perf_counter() - t0
    for name in ("truth_actors", "ego_pose"):
        tables[name] = tables[name].set_column(
            0, "run_id", pa.array([run_id] * tables[name].num_rows, pa.string())
        )
    t0 = time.perf_counter()
    tables.update(sense(tables["truth_actors"], static_map, suite, sensing_rng(cfg.seed)))
    timings["sensing"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    pose = tables["ego_pose"]
    times: dict[int, list[int]] = defaultdict(list)
    for sid, t in zip(pose["receiver_id"].to_pylist(), pose["t_ms"].to_pylist(), strict=True):
        times[sid].append(t)
    track_tables, track_summary = track(
        tables["sensor_detections"], tables["sensors"], tcfg,
        station_times={k: np.array(sorted(v)) for k, v in times.items()},
    )  # fmt: skip
    tables.update(track_tables)
    timings["tracking"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    msg_tables, stats = build_messages(
        tables["observer_tracks"], tables["truth_actors"], tables["sensors"], mcfg,
        messages_rng(cfg.seed),
    )  # fmt: skip
    tables.update(msg_tables)
    timings["messages"] = time.perf_counter() - t0
    run_dir = Path(out_dir) / "runs" / run_id
    t0 = time.perf_counter()
    contract_io.write_run(run_dir, tables, static_map)
    timings["write"] = time.perf_counter() - t0
    summary = {"run_id": run_id, "messages": stats, "tracker": track_summary, "timings_s": timings}
    return run_dir, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/scenarios/<name>.yaml")
    parser.add_argument("--sensors", default=str(SENSOR_CONFIG_DIR / "suites.yaml"))
    parser.add_argument("--tracker", default=str(TRACKER_CONFIG))
    parser.add_argument("--messages", default=None, help="configs/channel/messages.yaml")
    parser.add_argument("--out", required=True, help="dataset version directory")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--lidar", action="store_true", help="add lidar_360 to CPM senders")
    args = parser.parse_args(argv)
    cfg = load_scenario(args.config)
    if args.seed is not None:
        cfg = replace(cfg, seed=args.seed)
    suite = load_suite(args.sensors)
    if args.lidar:
        suite = load_suite_with(suite, cpm_sender_lidar=True)
    mcfg = load_messages_config(args.messages) if args.messages else load_messages_config()
    run_dir, summary = generate(cfg, suite, load_tracker_config(args.tracker), mcfg, args.out)
    print(f"run_dir: {run_dir}")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
