"""Controlled attack injection on transmitted CPMs (Member 1, task M1-5).

    python -m exfmd.sim.attacks --config configs/scenarios/gyrovia_default.yaml \
        --attacks configs/attacks/attacks_mvp.yaml --out datasets/dev/attacks/

`inject(tx_tables, truth_tables, cfg, rng)` edits the cpm_messages_tx / cpm_objects_tx rows of
attacker stations (truth_actors.is_attacker) and returns the edited tables plus the
injection_log (TRUTH, one row per edit). The attacker's CAMs stay honest and are not touched.

Episodes. Each attacker gets `episodes_per_attacker` episodes. Type: uniform over `enabled`;
variant: drawn from `variant_mix`; duration: uniform in `episode_duration_s` on the 100 ms grid;
onset: uniform on the 100 ms grid over the attacker's recorded CPM window
[first t_gen, last t_gen - min_active_s]. Vehicles cross the small networks in a few seconds, so
an episode may run past the attacker's last message (it is then cut short by the departure;
t_end_ms stays the scheduled end).
Episodes of one attacker keep at least `min_gap_s` between them (rejection sampling; an episode
that cannot be placed is skipped and counted in the statistics). An episode affects only the
attacker's own messages with t_start_ms <= t_gen_ms <= t_end_ms.

Attacks (increment A):
- ghost / naive: one object with an unused local_object_id, placed 10-60 m ahead inside a
  random one of the sender's declared sensor FoVs (relative to its declared reference pose),
  random class, initial speed uniform up to 1.5 x the class maximum, velocity random walk;
  included in every attacker message of the episode. Sigmas are fixed config values.
- ghost / stealthy: a car (or truck_bus) born inside the sender's declared FoV, within an edge
  band of its range or angular border, on a drivable lane centreline (sumolib, passenger lanes,
  internal junction lanes included), moving along the lane in its direction of travel at a
  plausible speed (speed limit of the lane and of the class, curvature-limited lateral
  acceleration, bounded and jerk-limited longitudinal acceleration). Its sigmas, rho and
  cls_conf are copied from one of the sender's genuine objects of that class and its initial
  age from the sender's genuine new tracks. It is included only when the ETSI vehicle rules
  (cpm.vehicle_reason) make it due. It ends once it has been outside every declared FoV for
  stealthy_coast_ms (1000 ms, the tracker's max_missed_ms), as a coasting track would.
- pos_offset (a real object of the attacker's messages, chosen with probability proportional to
  its number of inclusions in the window; followed until its track ID is reused):
  naive adds a constant offset of 10-50 m in a random direction; stealthy drifts at 0.2-1 m/s
  in a random direction from the target's first inclusion in the episode, capped at 5 m.

Attacks (increment B; a target is again chosen with probability proportional to its number of
inclusions in the window, among eligible objects, and followed until its track ID is reused):
- drop: the real object disappears from the attacker's messages. naive: the object nearest to
  the sender at the first window message, in every message; stealthy: only in messages where the
  sender's best detection of that actor at that step has visible_frac < 0.7 (no detection counts
  as 0). Only objects with a source actor are dropped (drop labels need it), and never below the
  smallest n_objects of genuine traffic.
- vel_tamper: naive multiplies the velocity by 2 or -1 (position untouched); stealthy adds a bias
  of 1-3 m/s along (or against) the object's initial direction of motion, ramped in at
  stealthy_ramp_frac x the class acceleration bound, and shifts the position by the integral of
  the bias, so position and velocity stay consistent. The bias is reduced where it would take
  the reported speed above max(class bound, genuine speed): it never makes an object faster than
  its class allows, and leaves an already too fast genuine report no faster.
- class_flip: naive car <-> pedestrian, stealthy pedestrian <-> cyclist; stealthy also replaces
  cls_conf by one of the sender's genuine confidences for the new class. The row is conformed to
  the new class's genuine null pattern (a velocity, if needed, is the finite difference of the
  object's reported positions).
- replay: each attacker message of the episode carries instead the objects of the attacker's
  own genuine message from 2-5 s earlier, at their old world positions (dx, dy re-expressed
  from the current reference). naive keeps their old t_meas_ms and age_ms; stealthy sets
  t_meas_ms to now and ages them by the delay. The header (t_gen_ms, reference) stays that of
  the transmission slot, which the channel model uses for delivery. Logged per object as drop
  (current object not in the replayed set), add (replayed object not in the current set) or
  modify (present in both).

Invariants. Edits never create or delete messages, never change t_gen_ms, keep the per-class
null pattern of genuine objects (taken from the genuine traffic of the run), use the contract
quantisation grids, and never push a message above the largest n_objects seen in genuine traffic
(an add that would is skipped). Ghost IDs are not used by any of the sender's observer tracks
within 2 s of the episode.

injection_log: edit_id = f"{episode_id}-{k}", episode_id = f"{attacker_station_id}-e{n}".
A row is written only for a change that survives quantisation. params_json carries the
magnitude: offset_x_m, offset_y_m, magnitude_m (pos_offset; plus rate_m_s when stealthy) or
cls, range_m, speed_m_s, x_m, y_m (ghost); range_m, visible_frac (drop); mode, dvx_m_s, dvy_m_s,
magnitude_m_s (+ offset_x_m, offset_y_m, bias_m_s when stealthy) (vel_tamper); from_cls, to_cls,
cls_conf (class_flip); source_msg_id, delay_ms (+ magnitude_m for modify) (replay).
t_start_ms / t_end_ms are the episode window.

Randomness: one Generator, consumed in a fixed order (attackers by station_id, then episodes by
onset). The pipeline uses SeedSequence(seed) child ATTACK_STREAM.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import exfmd.contract.io as contract_io  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from exfmd.contract.config import config_hash, load_config
from exfmd.contract.enums import AttackType, ObjectClass, Variant
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import (
    quantise_position,
    quantise_sigma,
    quantise_velocity,
    wrap_angle,
)
from exfmd.contract.validate import validate_table
from exfmd.sim.cam import CpmConfig, MessagesConfig, load_messages_config
from exfmd.sim.cpm import _Included, _speed_heading, vehicle_reason
from exfmd.sim.scenario import NETWORKS_DIR, REPO_ROOT, STEP_MS, ScenarioConfig, load_scenario
from exfmd.sim.sensors import SENSOR_CONFIG_DIR, SensorSuite, load_suite, load_suite_with
from exfmd.sim.tracker import TRACKER_CONFIG, TrackerConfig, load_tracker_config

ATTACK_CONFIG_DIR = REPO_ROOT / "configs" / "attacks"
ATTACK_STREAM = 5  # SeedSequence child index (truth 0-2, sensing 3, messages 4)
CLASS_KEYS = {
    int(ObjectClass.PEDESTRIAN): "pedestrian",
    int(ObjectClass.CYCLIST): "cyclist",
    int(ObjectClass.CAR): "car",
    int(ObjectClass.TRUCK_BUS): "truck_bus",
}
NULLABLE_OBJECT_COLUMNS = ("vx", "vy", "sigma_vx", "sigma_vy", "ax", "ay", "length", "width")
ID_GUARD_MS = 2000
SMOOTH_HALF = 9  # samples of 0.5 m on each side of the path smoothing window
IMPLEMENTED = (AttackType.GHOST, AttackType.POS_OFFSET, AttackType.DROP, AttackType.VEL_TAMPER,
               AttackType.CLASS_FLIP, AttackType.REPLAY)  # fmt: skip


# --------------------------------------------------------------------- configuration


@dataclass(frozen=True)
class ClassLimits:
    """Plausible kinematics per class (keys: pedestrian, cyclist, car, truck_bus)."""

    speed_m_s: dict[str, float] = field(
        default_factory=lambda: {"pedestrian": 2.0, "cyclist": 7.0, "car": 36.0, "truck_bus": 25.0}
    )
    accel_m_s2: dict[str, float] = field(
        default_factory=lambda: {"pedestrian": 1.5, "cyclist": 2.0, "car": 3.0, "truck_bus": 1.5}
    )
    lat_accel_m_s2: float = 2.5


@dataclass(frozen=True)
class GhostConfig:
    naive_ahead_m: tuple[float, float] = (10.0, 60.0)
    naive_speed_factor: float = 1.5
    naive_walk_m_s2: float = 3.0  # random-walk acceleration std per axis (m/s per sqrt(s))
    naive_sigma_m: float = 0.5
    naive_sigma_m_s: float = 0.5
    naive_cls_conf: float = 0.9
    stealthy_edge_m: float = 10.0  # range band inside the declared range
    stealthy_edge_deg: float = 5.0  # angular band inside the declared FoV border
    stealthy_truck_share: float = 0.1
    stealthy_speed_frac: tuple[float, float] = (0.5, 1.0)  # of min(lane limit, class max)
    stealthy_accel_frac: float = 0.6  # longitudinal accel used, as a fraction of the class bound
    stealthy_jerk_m_s3: float = 1.0
    stealthy_retarget_s: tuple[float, float] = (3.0, 8.0)
    stealthy_clearance_m: float = 5.0  # min distance from genuine objects at birth
    stealthy_lookahead_m: float = 15.0  # the path this far ahead must be inside the FoV
    stealthy_tries: int = 200
    stealthy_coast_ms: int = 1000  # kept while outside the FoV, like a coasting track


@dataclass(frozen=True)
class PosOffsetConfig:
    naive_offset_m: tuple[float, float] = (10.0, 50.0)
    stealthy_rate_m_s: tuple[float, float] = (0.2, 1.0)
    stealthy_max_m: float = 5.0


@dataclass(frozen=True)
class DropConfig:
    stealthy_visible_frac: float = 0.7  # drop only while the sender sees less than this


@dataclass(frozen=True)
class VelTamperConfig:
    naive_modes: tuple[str, ...] = ("double", "reverse")
    stealthy_bias_m_s: tuple[float, float] = (1.0, 3.0)
    stealthy_ramp_frac: float = 0.5  # bias ramp-in rate, fraction of the class acceleration bound


@dataclass(frozen=True)
class ClassFlipConfig:
    naive_pair: tuple[str, str] = ("car", "pedestrian")
    stealthy_pair: tuple[str, str] = ("pedestrian", "cyclist")


@dataclass(frozen=True)
class ReplayConfig:
    delay_s: tuple[float, float] = (2.0, 5.0)  # age of the replayed message


@dataclass(frozen=True)
class AttackConfig:
    enabled: tuple[str, ...] = ("ghost", "pos_offset")
    variant_mix: dict[str, float] = field(default_factory=lambda: {"naive": 0.5, "stealthy": 0.5})
    episodes_per_attacker: int = 2
    episode_duration_s: tuple[float, float] = (5.0, 20.0)
    min_gap_s: float = 5.0
    min_active_s: float = 2.0
    max_schedule_tries: int = 100
    classes: ClassLimits = field(default_factory=ClassLimits)
    ghost: GhostConfig = field(default_factory=GhostConfig)
    pos_offset: PosOffsetConfig = field(default_factory=PosOffsetConfig)
    drop: DropConfig = field(default_factory=DropConfig)
    vel_tamper: VelTamperConfig = field(default_factory=VelTamperConfig)
    class_flip: ClassFlipConfig = field(default_factory=ClassFlipConfig)
    replay: ReplayConfig = field(default_factory=ReplayConfig)

    def __post_init__(self) -> None:
        object.__setattr__(self, "enabled", tuple(str(a) for a in self.enabled))
        for name in self.enabled:
            if AttackType(name) not in IMPLEMENTED:
                raise ValueError(f"attack type {name!r} is not implemented")
        if set(self.variant_mix) - {str(v) for v in Variant}:
            raise ValueError("variant_mix keys must be naive and/or stealthy")
        w = [float(v) for v in self.variant_mix.values()]
        if any(v < 0 for v in w) or sum(w) <= 0:
            raise ValueError("variant_mix weights must be non-negative with a positive sum")
        lo, hi = self.episode_duration_s
        if not 0 < lo <= hi or self.min_gap_s < 0 or self.episodes_per_attacker < 0:
            raise ValueError("invalid episode duration, gap or count")
        if set(self.vel_tamper.naive_modes) - {"double", "reverse"}:
            raise ValueError("vel_tamper.naive_modes must be double and/or reverse")
        names = set(CLASS_KEYS.values())
        if not set(self.class_flip.naive_pair) | set(self.class_flip.stealthy_pair) <= names:
            raise ValueError(f"class_flip pairs must use {sorted(names)}")
        if self.replay.delay_s[0] < 2.0:
            raise ValueError("replay.delay_s must be at least 2 s")


def load_attack_config(path: str | Path) -> AttackConfig:
    return load_config(path, AttackConfig)


def attack_rng(seed: int) -> np.random.Generator:
    child = np.random.SeedSequence(seed).spawn(ATTACK_STREAM + 1)[ATTACK_STREAM]
    return np.random.default_rng(child)


# --------------------------------------------------------------------- lanes


@dataclass(frozen=True)
class Lane:
    lane_id: str
    shape: np.ndarray  # (n, 2) centreline in W, in driving direction
    speed: float  # speed limit, m/s
    successors: tuple[tuple[np.ndarray, float, str], ...] = ()  # (via shape, via speed, to lane)


def _clean(points) -> np.ndarray:
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    keep = np.ones(len(pts), bool)
    keep[1:] = np.hypot(*np.diff(pts, axis=0).T) > 1e-6
    return pts[keep]


@lru_cache(maxsize=4)
def load_lanes(net_file: str) -> dict[str, Lane]:
    """Passenger lanes of a SUMO network with their junction connections (headless sumolib)."""
    import sumolib

    net = sumolib.net.readNet(str(net_file), withInternal=True)
    lanes: dict[str, Lane] = {}
    for edge in net.getEdges(withInternal=False):
        for lane in edge.getLanes():
            if not lane.allows("passenger"):
                continue
            succ = []
            for conn in lane.getOutgoing():
                to = conn.getToLane()
                if to.getEdge().isSpecial() or not to.allows("passenger"):
                    continue
                via_pts, via_speed, via = [], math.inf, conn.getViaLaneID()
                while via:
                    v = net.getLane(via)
                    via_pts.extend(v.getShape())
                    via_speed = min(via_speed, v.getSpeed())
                    outs = v.getOutgoing()
                    via = outs[0].getViaLaneID() if outs else ""
                succ.append((_clean(via_pts) if via_pts else np.zeros((0, 2)),
                             via_speed if via_pts else to.getSpeed(), to.getID()))  # fmt: skip
            lanes[lane.getID()] = Lane(lane.getID(), _clean(lane.getShape()), lane.getSpeed(),
                                       tuple(succ))  # fmt: skip
    return lanes


def network_of(run_id: str) -> str:
    """Network name from the contract run_id convention {network}-{hash8}-s{seed}."""
    return run_id.rsplit("-", 2)[0]


def lanes_for_run(run_id: str) -> dict[str, Lane]:
    net = network_of(run_id)
    return load_lanes(str(NETWORKS_DIR / net / f"{net}.net.xml"))


@dataclass
class _LaneIndex:
    pts: np.ndarray  # sample points (m, 2)
    lane: list[str]
    s: np.ndarray  # arc length of each sample on its lane


def _lane_index(lanes: dict[str, Lane], step_m: float = 1.0) -> _LaneIndex:
    pts, ids, ss = [], [], []
    for lid in sorted(lanes):
        shape = lanes[lid].shape
        if len(shape) < 2:
            continue
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(shape, axis=0).T))])
        s = np.arange(0.0, cum[-1], step_m)
        pts.append(np.column_stack([np.interp(s, cum, shape[:, 0]),
                                    np.interp(s, cum, shape[:, 1])]))  # fmt: skip
        ids.extend([lid] * len(s))
        ss.append(s)
    if not pts:
        return _LaneIndex(np.zeros((0, 2)), [], np.zeros(0))
    return _LaneIndex(np.vstack(pts), ids, np.concatenate(ss))


@dataclass
class _Path:
    s: np.ndarray  # arc length of the smoothed samples (about 0.5 m apart)
    xy: np.ndarray
    theta: np.ndarray  # unwrapped tangent heading
    v_cap: np.ndarray  # speed cap incl. curvature and braking look-ahead


def _build_path(lanes, lane_id, s0, length, vmax, a_lat, a_brake, rng) -> _Path | None:
    lane = lanes[lane_id]
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(lane.shape, axis=0).T))])
    start = np.array([np.interp(s0, cum, lane.shape[:, 0]), np.interp(s0, cum, lane.shape[:, 1])])
    # Keep the lane geometry behind the start so that smoothing does not move the start point.
    s_back = max(0.0, s0 - 2.0 * SMOOTH_HALF)
    back = np.array([np.interp(s_back, cum, lane.shape[:, 0]),
                     np.interp(s_back, cum, lane.shape[:, 1])])  # fmt: skip
    pieces = [(np.vstack([back, lane.shape[(cum > s_back) & (cum < s0)], start,
                          lane.shape[cum > s0]]), lane.speed)]  # fmt: skip
    total = cum[-1] - s0
    current = lane
    while total < length and current.successors:
        via, via_speed, to = current.successors[int(rng.integers(len(current.successors)))]
        if len(via):
            pieces.append((via, via_speed))
            total += float(np.hypot(*np.diff(via, axis=0).T).sum())
        current = lanes[to]
        pieces.append((current.shape, current.speed))
        total += float(np.hypot(*np.diff(current.shape, axis=0).T).sum())
    pts, lim = [], []
    for shape, speed in pieces:
        pts.append(shape)
        lim.extend([speed] * len(shape))
    pts = np.vstack(pts)
    lim = np.asarray(lim, dtype=float)
    keep = np.ones(len(pts), bool)
    keep[1:] = np.hypot(*np.diff(pts, axis=0).T) > 1e-6
    pts, lim = pts[keep], lim[keep]
    if len(pts) < 2:
        return None
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    raw = np.arange(0.0, cum[-1], 0.5)
    xy = np.column_stack([np.interp(raw, cum, pts[:, 0]), np.interp(raw, cum, pts[:, 1])])
    limit = lim[np.clip(np.searchsorted(cum, raw, side="right") - 1, 0, len(lim) - 1)]
    # Lane/junction joints are kinks: smooth the geometry (two passes of a 9 m moving average,
    # endpoints held), then re-parametrise by arc length.
    for _ in range(2):
        pad = np.vstack([np.repeat(xy[:1], SMOOTH_HALF, 0), xy, np.repeat(xy[-1:], SMOOTH_HALF, 0)])
        kernel = np.ones(2 * SMOOTH_HALF + 1) / (2 * SMOOTH_HALF + 1)
        xy = np.column_stack([np.convolve(pad[:, i], kernel, mode="valid") for i in (0, 1)])
    step = np.hypot(*np.diff(xy, axis=0).T)
    keep = np.concatenate([[True], step > 1e-9])
    xy, limit = xy[keep], limit[keep]
    i0 = int(np.argmin(np.hypot(xy[:, 0] - start[0], xy[:, 1] - start[1])))
    xy, limit = xy[i0:], limit[i0:]
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    if len(s) < 3:
        return None
    d = np.gradient(xy, s, axis=0)
    theta = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
    curv = np.abs(np.gradient(theta, s))
    span = 8  # conservative: the largest curvature within about +-4 m
    curv = np.max(np.lib.stride_tricks.sliding_window_view(
        np.pad(curv, span, mode="edge"), 2 * span + 1), axis=1)  # fmt: skip
    v_lim = np.minimum(np.minimum(limit, vmax), np.sqrt(a_lat / np.maximum(curv, 1e-9)))
    cap = v_lim.copy()
    for j in range(len(s) - 2, -1, -1):  # braking look-ahead
        cap[j] = min(cap[j], math.sqrt(cap[j + 1] ** 2 + 2.0 * a_brake * (s[j + 1] - s[j])))
    return _Path(s, xy, theta, cap)


def _drive(path: _Path, n_steps: int, cfg: GhostConfig, vmax: float, a_max: float, rng):
    """Smooth speed profile along a path on the 100 ms grid: (xy, v_vec, speed) per step."""
    dt = STEP_MS / 1000.0
    a_gen = cfg.stealthy_accel_frac * a_max
    lo, hi = cfg.stealthy_speed_frac
    target = float(rng.uniform(lo, hi))
    s, v, a = 0.0, min(target * vmax, float(path.v_cap[0])), 0.0
    next_retarget = float(rng.uniform(*cfg.stealthy_retarget_s))
    out_xy, out_v, out_speed = [], [], []
    for k in range(n_steps):
        if s > path.s[-1]:
            break
        out_xy.append(np.array([np.interp(s, path.s, path.xy[:, 0]),
                                np.interp(s, path.s, path.xy[:, 1])]))  # fmt: skip
        th = float(np.interp(s, path.s, path.theta))
        out_v.append(v * np.array([math.cos(th), math.sin(th)]))
        out_speed.append(v)
        if k * dt >= next_retarget:
            target = float(rng.uniform(lo, hi))
            next_retarget += float(rng.uniform(*cfg.stealthy_retarget_s))
        cap = float(np.interp(s, path.s, path.v_cap))
        desired = min(target * vmax, cap)
        a_des = float(np.clip((desired - v) / 2.0, -a_gen, a_gen))
        if v > cap:  # curvature ahead: brake at the class bound without jerk limit
            a = -a_max * 0.8
        else:
            jerk = cfg.stealthy_jerk_m_s3 * dt
            a += float(np.clip(a_des - a, -jerk, jerk))
        a = float(np.clip(a, -a_max * 0.8, a_gen))
        v_new = max(0.0, v + a * dt)
        a = (v_new - v) / dt
        s += 0.5 * (v + v_new) * dt
        v = v_new
    return out_xy, out_v, out_speed


# --------------------------------------------------------------------- scene index


@dataclass
class Episode:
    episode_id: str
    station_id: int
    attack_type: str
    variant: str
    t_start_ms: int
    t_end_ms: int


@dataclass
class _Scene:
    run_id: str
    msgs: dict[str, dict]  # msg_id -> header row (mutable copy)
    objs: dict[str, dict[int, dict]]  # msg_id -> lid -> object row (mutable copy)
    by_station: dict[int, list[str]]  # station -> msg_ids sorted by t_gen
    sensors: dict[int, list[dict]]
    track_times: dict[int, dict[int, np.ndarray]]  # station -> lid -> sorted t_ms
    source: dict[tuple[int, int, int], str | None]  # (station, t, lid) -> actor
    patterns: dict[int, tuple[bool, ...]]
    pool: dict[tuple[int | None, int], list[dict]]  # (station or None, cls) -> genuine objects
    first_ages: dict[int | None, list[int]]
    n_max: int
    n_min: int
    genuine: dict[str, dict[int, dict]]  # pristine copy of objs
    visible: dict[tuple[int, int, str], float]  # (station, t, actor) -> max visible_frac
    cpm: CpmConfig
    lanes_fn: object
    _lanes: dict | None = None
    _lane_index: _LaneIndex | None = None

    def lanes(self):
        if self._lanes is None:
            self._lanes = self.lanes_fn()
            self._lane_index = _lane_index(self._lanes)
        return self._lanes, self._lane_index


def _pattern(row: dict) -> tuple[bool, ...]:
    return tuple(row[c] is not None for c in NULLABLE_OBJECT_COLUMNS)


def _scene(run_id: str, tx: dict, truth: dict, cpm: CpmConfig, lanes_fn) -> _Scene:
    msgs = {r["msg_id"]: dict(r) for r in tx["cpm_messages_tx"].to_pylist()}
    objs: dict[str, dict[int, dict]] = {m: {} for m in msgs}
    genuine: dict[str, dict[int, dict]] = {m: {} for m in msgs}
    for r in tx["cpm_objects_tx"].to_pylist():
        objs[r["msg_id"]][r["local_object_id"]] = dict(r)
        genuine[r["msg_id"]][r["local_object_id"]] = r
    visible: dict[tuple[int, int, str], float] = {}
    dets = truth.get("sensor_detections")
    if dets is not None:
        cols = [dets[c].to_pylist() for c in ("station_id", "t_ms", "source_actor_id",
                                               "visible_frac")]  # fmt: skip
        for s, t, actor, v in zip(*cols, strict=True):
            if actor is not None and v > visible.get((s, t, actor), -1.0):
                visible[(s, t, actor)] = v
    by_station: dict[int, list[str]] = defaultdict(list)
    for m, r in msgs.items():
        by_station[r["station_id"]].append(m)
    for s in by_station:
        by_station[s].sort(key=lambda m: (msgs[m]["t_gen_ms"], int(m.rsplit("-", 1)[1])))
    sensors_table = tx.get("sensors", truth.get("sensors"))
    sensors: dict[int, list[dict]] = defaultdict(list)
    if sensors_table is not None:
        for r in sensors_table.to_pylist():
            sensors[r["station_id"]].append(r)
    times: dict[int, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    source = {}
    tracks = truth.get("observer_tracks")
    if tracks is not None:
        cols = [tracks[c].to_pylist() for c in ("station_id", "t_ms", "local_object_id",
                                                 "source_actor_id")]  # fmt: skip
        for s, t, lid, actor in zip(*cols, strict=True):
            times[s][lid].append(t)
            source[(s, t, lid)] = actor
    track_times = {s: {lid: np.array(sorted(v)) for lid, v in d.items()} for s, d in times.items()}
    counts: dict[int, Counter] = defaultdict(Counter)
    pool: dict[tuple, list[dict]] = defaultdict(list)
    first_ages: dict[int | None, list[int]] = defaultdict(list)
    for s, ids in by_station.items():
        seen: dict[int, int] = {}
        for m in ids:
            for lid, o in genuine[m].items():
                counts[o["cls"]][_pattern(o)] += 1
                pool[(s, o["cls"])].append(o)
                pool[(None, o["cls"])].append(o)
                if lid not in seen or o["age_ms"] < seen[lid]:
                    first_ages[s].append(o["age_ms"])
                    first_ages[None].append(o["age_ms"])
                seen[lid] = o["age_ms"]
    overall: Counter = sum(counts.values(), Counter())
    default = overall.most_common(1)[0][0] if overall else (True,) * 4 + (False,) * 4
    patterns = {c: (counts[c].most_common(1)[0][0] if counts[c] else default) for c in CLASS_KEYS}
    n_max = max((r["n_objects"] for r in msgs.values()), default=0)
    n_min = min((r["n_objects"] for r in msgs.values()), default=0)
    return _Scene(run_id, msgs, objs,
                  dict(by_station), dict(sensors), track_times, source, patterns, dict(pool),
                  dict(first_ages), n_max, n_min, genuine, visible, cpm, lanes_fn)  # fmt: skip


# --------------------------------------------------------------------- scheduling


def schedule_episodes(windows: dict[int, tuple[int, int]], cfg: AttackConfig, rng) -> tuple[
    list[Episode], int
]:
    """Episodes per attacker (sorted by station). Returns (episodes, number skipped)."""
    episodes: list[Episode] = []
    skipped = 0
    variants = sorted(cfg.variant_mix)
    w = np.asarray([float(cfg.variant_mix[v]) for v in variants])
    w = w / w.sum()
    gap = round(cfg.min_gap_s * 1000)
    lo_ms, hi_ms = (round(d * 1000 / STEP_MS) for d in cfg.episode_duration_s)
    active = round(cfg.min_active_s * 1000 / STEP_MS) * STEP_MS
    for sid in sorted(windows):
        w0, w1 = windows[sid]
        placed: list[tuple[int, int]] = []
        drawn: list[tuple[str, str, int, int]] = []
        for _ in range(cfg.episodes_per_attacker):
            kind = cfg.enabled[int(rng.integers(len(cfg.enabled)))] if cfg.enabled else None
            variant = variants[int(rng.choice(len(variants), p=w))]
            dur = int(rng.integers(lo_ms, hi_ms + 1)) * STEP_MS
            onset = None
            for _try in range(cfg.max_schedule_tries):
                latest = w1 - active
                if kind is None or latest < w0:
                    break
                t0 = w0 + int(rng.integers(0, (latest - w0) // STEP_MS + 1)) * STEP_MS
                if all(t0 > e + gap or t0 + dur < s - gap for s, e in placed):
                    onset = t0
                    break
            if onset is None:
                skipped += 1
                continue
            placed.append((onset, onset + dur))
            drawn.append((kind, variant, onset, onset + dur))
        for n, (kind, variant, t0, t1) in enumerate(sorted(drawn, key=lambda d: d[2])):
            episodes.append(Episode(f"{sid}-e{n}", sid, kind, variant, t0, t1))
    return episodes, skipped


# --------------------------------------------------------------------- edits


class _Log:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.rows: list[dict] = []
        self.k: Counter = Counter()

    def add(self, ep: Episode, op: str, msg_id: str, lid: int, target, params: dict) -> None:
        eid = f"{ep.episode_id}-{self.k[ep.episode_id]}"
        self.k[ep.episode_id] += 1
        self.rows.append(dict(
            run_id=self.run_id, edit_id=eid, episode_id=ep.episode_id,
            attacker_station_id=ep.station_id, attack_type=ep.attack_type, variant=ep.variant,
            op=op, msg_id=msg_id, local_object_id=int(lid), target_actor_id=target,
            params_json=json.dumps(params, sort_keys=True), t_start_ms=ep.t_start_ms,
            t_end_ms=ep.t_end_ms,
        ))  # fmt: skip

    def table(self) -> pa.Table:
        schema = SCHEMAS["injection_log"]
        return pa.table({f.name: pa.array([r[f.name] for r in self.rows], type=f.type)
                         for f in schema}, schema=schema)  # fmt: skip


def _window(sc: _Scene, ep: Episode) -> list[str]:
    return [m for m in sc.by_station.get(ep.station_id, [])
            if ep.t_start_ms <= sc.msgs[m]["t_gen_ms"] <= ep.t_end_ms]  # fmt: skip


def _in_fov(sensors: list[dict], ref, point, margin_m=0.0, margin_rad=0.0) -> bool:
    rx, ry, rh = ref
    r = math.hypot(point[0] - rx, point[1] - ry)
    bearing = math.atan2(point[1] - ry, point[0] - rx) - rh
    for s in sensors:
        off = abs(wrap_angle(bearing - s["fov_center_rad"]))
        if r <= s["range_m"] - margin_m and off <= s["fov_width_rad"] / 2 - margin_rad:
            return True
    return False


def _free_lid(sc: _Scene, sid: int, t0: int, t1: int, rng, sequential: bool) -> int | None:
    """A local_object_id unused by the sender's tracks within ID_GUARD_MS of [t0, t1]."""
    times = sc.track_times.get(sid, {})
    busy = set()
    for m in sc.by_station.get(sid, []):  # transmitted IDs (normally a subset of tracks)
        if t0 - ID_GUARD_MS <= sc.msgs[m]["t_gen_ms"] <= t1 + ID_GUARD_MS:
            busy.update(sc.objs[m])
    for lid, ts in times.items():
        i = bisect_left(ts, t0 - ID_GUARD_MS)
        if i < len(ts) and ts[i] <= t1 + ID_GUARD_MS:
            busy.add(lid)
    if sequential:  # next ID after everything the tracker assigns up to the guard end
        used = [lid for lid, ts in times.items() if len(ts) and ts[0] <= t1 + ID_GUARD_MS]
        start = (max(used) + 1) if used else 1
        for c in range(start, start + (1 << 16)):
            lid = (c - 1) % 65535 + 1
            if lid not in busy:
                return lid
        return None
    free = np.setdiff1d(np.arange(1, 1 << 16), np.fromiter(busy, int, len(busy)))
    return int(free[rng.integers(len(free))]) if len(free) else None


def _object_row(sc, run_id, msg, lid, cls, t, xy, v, sig, cls_conf, age) -> dict:
    """A ghost object with the genuine null pattern of its class."""
    present = dict(zip(NULLABLE_OBJECT_COLUMNS, sc.patterns[cls], strict=True))
    vals = {"vx": quantise_velocity(v[0]), "vy": quantise_velocity(v[1]),
            "sigma_vx": quantise_sigma(sig["sigma_vx"]),
            "sigma_vy": quantise_sigma(sig["sigma_vy"]),
            "ax": 0.0, "ay": 0.0, "length": 4.5, "width": 1.8}  # fmt: skip
    row = dict(
        run_id=run_id, msg_id=msg["msg_id"], local_object_id=int(lid), t_meas_ms=int(t),
        dx=quantise_position(xy[0] - msg["ref_x"]), dy=quantise_position(xy[1] - msg["ref_y"]),
        sigma_x=quantise_sigma(sig["sigma_x"]), sigma_y=quantise_sigma(sig["sigma_y"]),
        rho_xy=float(sig["rho_xy"]), cls=int(cls), cls_conf=float(cls_conf), age_ms=int(age),
    )  # fmt: skip
    for c in NULLABLE_OBJECT_COLUMNS:
        row[c] = vals[c] if present[c] else None
    return row


def _add(sc: _Scene, log: _Log, ep: Episode, msg_id: str, row: dict, params: dict) -> bool:
    if len(sc.objs[msg_id]) >= sc.n_max or row["local_object_id"] in sc.objs[msg_id]:
        return False
    sc.objs[msg_id][row["local_object_id"]] = row
    log.add(ep, "add", msg_id, row["local_object_id"], None, params)
    return True


def _sample_sigmas(sc: _Scene, sid: int, cls: int, rng) -> dict:
    rows = sc.pool.get((sid, cls)) or sc.pool.get((None, cls)) or [
        o for (s, _c), v in sc.pool.items() if s is None for o in v
    ]
    if not rows:
        return {"sigma_x": 0.5, "sigma_y": 0.5, "rho_xy": 0.0, "sigma_vx": 0.5, "sigma_vy": 0.5,
                "cls_conf": 0.9}  # fmt: skip
    r = rows[int(rng.integers(len(rows)))]
    return {k: (r[k] if r[k] is not None else 0.5)
            for k in ("sigma_x", "sigma_y", "rho_xy", "sigma_vx", "sigma_vy", "cls_conf")}


def _first_age(sc: _Scene, sid: int, rng) -> int:
    ages = sc.first_ages.get(sid) or sc.first_ages.get(None) or [300]
    return int(ages[int(rng.integers(len(ages)))])


def _ghost(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    ids = _window(sc, ep)
    sensors = sc.sensors.get(ep.station_id, [])
    if not ids or not sensors:
        return
    g, lim = cfg.ghost, cfg.classes
    if ep.variant == Variant.NAIVE:
        _ghost_naive(sc, ep, ids, sensors, g, lim, rng, log)
    else:
        _ghost_stealthy(sc, ep, ids, sensors, g, lim, rng, log)


def _ghost_naive(sc, ep, ids, sensors, g: GhostConfig, lim: ClassLimits, rng, log) -> None:
    m0 = sc.msgs[ids[0]]
    usable = [s for s in sensors if s["range_m"] >= g.naive_ahead_m[0]]
    if not usable:
        return
    s = usable[int(rng.integers(len(usable)))]
    d = float(rng.uniform(g.naive_ahead_m[0], min(g.naive_ahead_m[1], s["range_m"])))
    b = m0["ref_heading"] + s["fov_center_rad"] + float(rng.uniform(-0.5, 0.5)) * s["fov_width_rad"]
    xy = np.array([m0["ref_x"] + d * math.cos(b), m0["ref_y"] + d * math.sin(b)])
    cls = int(sorted(CLASS_KEYS)[int(rng.integers(len(CLASS_KEYS)))])
    vcap = g.naive_speed_factor * lim.speed_m_s[CLASS_KEYS[cls]]
    speed, direction = float(rng.uniform(0.0, vcap)), float(rng.uniform(-math.pi, math.pi))
    v = speed * np.array([math.cos(direction), math.sin(direction)])
    lid = _free_lid(sc, ep.station_id, m0["t_gen_ms"], ep.t_end_ms, rng, sequential=False)
    if lid is None:
        return
    sig = {"sigma_x": g.naive_sigma_m, "sigma_y": g.naive_sigma_m, "rho_xy": 0.0,
           "sigma_vx": g.naive_sigma_m_s, "sigma_vy": g.naive_sigma_m_s}  # fmt: skip
    age0 = _first_age(sc, ep.station_id, rng)
    dt = STEP_MS / 1000.0
    t, t0 = m0["t_gen_ms"], m0["t_gen_ms"]
    for m in ids:
        tm = sc.msgs[m]["t_gen_ms"]
        while t < tm:  # random walk on the 100 ms grid
            v = v + rng.normal(0.0, g.naive_walk_m_s2 * math.sqrt(dt), 2)
            sp = math.hypot(*v)
            if sp > vcap:
                v = v * (vcap / sp)
            xy = xy + v * dt
            t += STEP_MS
        msg = sc.msgs[m]
        row = _object_row(sc, sc.run_id, msg, lid, cls, tm, xy, v, sig, g.naive_cls_conf,
                          age0 + tm - t0)  # fmt: skip
        params = {"cls": cls, "range_m": round(math.hypot(xy[0] - msg["ref_x"],
                  xy[1] - msg["ref_y"]), 3), "speed_m_s": round(math.hypot(*v), 3),
                  "x_m": round(float(xy[0]), 3), "y_m": round(float(xy[1]), 3)}  # fmt: skip
        _add(sc, log, ep, m, row, params)


def _ghost_stealthy(sc, ep, ids, sensors, g: GhostConfig, lim: ClassLimits, rng, log) -> None:
    lanes, index = sc.lanes()
    if not len(index.pts):
        return
    cls = int(ObjectClass.TRUCK_BUS if rng.random() < g.stealthy_truck_share else ObjectClass.CAR)
    key = CLASS_KEYS[cls]
    vmax, a_max = lim.speed_m_s[key], lim.accel_m_s2[key]
    n_steps = (ep.t_end_ms - sc.msgs[ids[0]]["t_gen_ms"]) // STEP_MS + 1
    birth = None
    for i, m in enumerate(ids):
        msg = sc.msgs[m]
        ref = (msg["ref_x"], msg["ref_y"], msg["ref_heading"])
        rel = index.pts - np.array(ref[:2])
        r = np.hypot(rel[:, 0], rel[:, 1])
        bearing = np.arctan2(rel[:, 1], rel[:, 0]) - ref[2]
        edge = np.zeros(len(r), bool)
        inside = np.zeros(len(r), bool)
        for s in sensors:
            off = np.abs((bearing - s["fov_center_rad"] + np.pi) % (2 * np.pi) - np.pi)
            ins = (r <= s["range_m"]) & (off <= s["fov_width_rad"] / 2)
            inside |= ins
            edge |= ins & ((r >= s["range_m"] - g.stealthy_edge_m)
                           | (off >= s["fov_width_rad"] / 2 - math.radians(g.stealthy_edge_deg)))
        real = np.array([[msg["ref_x"] + o["dx"], msg["ref_y"] + o["dy"]]
                         for o in sc.objs[m].values()]).reshape(-1, 2)  # fmt: skip
        if len(real):
            dist = np.min(np.hypot(index.pts[:, None, 0] - real[None, :, 0],
                                   index.pts[:, None, 1] - real[None, :, 1]), axis=1)  # fmt: skip
            edge &= dist >= g.stealthy_clearance_m
        cand = np.flatnonzero(edge)
        if not len(cand):
            continue
        cand = cand[rng.permutation(len(cand))][: g.stealthy_tries]
        for c in cand:
            length = vmax * n_steps * STEP_MS / 1000.0 + 50.0
            path = _build_path(lanes, index.lane[c], float(index.s[c]), length, vmax,
                               lim.lat_accel_m_s2, 0.6 * a_max, rng)  # fmt: skip
            if path is None:
                continue
            j = min(int(np.searchsorted(path.s, g.stealthy_lookahead_m)), len(path.s) - 1)
            if _in_fov(sensors, ref, path.xy[j]):
                birth = (i, path)
                break
        if birth:
            break
    if birth is None:
        return
    i0, path = birth
    t0 = sc.msgs[ids[i0]]["t_gen_ms"]
    xy, vel, speed = _drive(path, (ep.t_end_ms - t0) // STEP_MS + 1, g, vmax, a_max, rng)
    lid = _free_lid(sc, ep.station_id, t0, ep.t_end_ms, rng, sequential=True)
    if lid is None:
        return
    sig = _sample_sigmas(sc, ep.station_id, cls, rng)
    age0 = _first_age(sc, ep.station_id, rng)
    state: _Included | None = None
    seen = t0
    for m in ids[i0:]:
        msg = sc.msgs[m]
        tm = msg["t_gen_ms"]
        k = (tm - t0) // STEP_MS
        if k >= len(xy):
            break
        ref = (msg["ref_x"], msg["ref_y"], msg["ref_heading"])
        if _in_fov(sensors, ref, xy[k]):
            seen = tm
        elif tm - seen >= g.stealthy_coast_ms:
            break  # out of the declared coverage for too long: the ghost track ends
        obj = {"x": float(xy[k][0]), "y": float(xy[k][1]), "vx": float(vel[k][0]),
               "vy": float(vel[k][1])}  # fmt: skip
        if vehicle_reason(state, tm, obj, sc.cpm) is None:
            continue
        row = _object_row(sc, sc.run_id, msg, lid, cls, tm, xy[k], vel[k], sig, sig["cls_conf"],
                          age0 + tm - t0)  # fmt: skip
        params = {"cls": cls, "range_m": round(math.hypot(xy[k][0] - msg["ref_x"],
                  xy[k][1] - msg["ref_y"]), 3), "speed_m_s": round(float(speed[k]), 3),
                  "x_m": round(float(xy[k][0]), 3), "y_m": round(float(xy[k][1]), 3)}  # fmt: skip
        if _add(sc, log, ep, m, row, params):
            sp, hd = _speed_heading(obj["vx"], obj["vy"])
            state = _Included(tm, obj["x"], obj["y"], sp, hd, tm, row["age_ms"])


def _pick_target(sc: _Scene, ids: list[str], rng) -> int | None:
    counts = Counter(lid for m in ids for lid in sc.objs[m])
    if not counts:
        return None
    lids = sorted(counts)
    w = np.asarray([counts[lid] for lid in lids], dtype=float)
    return lids[int(rng.choice(len(lids), p=w / w.sum()))]


def _target_messages(sc: _Scene, ids: list[str], lid: int) -> list[str]:
    """Window messages carrying the target, until its track ID is reused (age goes down)."""
    out, last_age = [], None
    for m in ids:
        o = sc.objs[m].get(lid)
        if o is None:
            continue
        if last_age is not None and o["age_ms"] < last_age:
            break
        last_age = o["age_ms"]
        out.append(m)
    return out


def _pos_offset(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    ids = _window(sc, ep)
    lid = _pick_target(sc, ids, rng)
    if lid is None:
        return
    p = cfg.pos_offset
    angle = float(rng.uniform(-math.pi, math.pi))
    u = (math.cos(angle), math.sin(angle))
    if ep.variant == Variant.NAIVE:
        mag_const, rate = float(rng.uniform(*p.naive_offset_m)), None
    else:
        mag_const, rate = None, float(rng.uniform(*p.stealthy_rate_m_s))
    targets = _target_messages(sc, ids, lid)
    t_first = sc.msgs[targets[0]]["t_gen_ms"]
    for m in targets:
        o = sc.objs[m][lid]
        t = sc.msgs[m]["t_gen_ms"]
        mag = mag_const if rate is None else min(rate * (t - t_first) / 1000.0, p.stealthy_max_m)
        dx, dy = quantise_position(o["dx"] + mag * u[0]), quantise_position(o["dy"] + mag * u[1])
        ox, oy = round(dx - o["dx"], 2), round(dy - o["dy"], 2)
        if ox == 0 and oy == 0:
            continue
        o["dx"], o["dy"] = dx, dy
        params = {"offset_x_m": ox, "offset_y_m": oy, "magnitude_m": round(math.hypot(ox, oy), 3)}
        if rate is not None:
            params["rate_m_s"] = round(rate, 4)
        log.add(ep, "modify", m, lid, sc.source.get((ep.station_id, t, lid)), params)


def _actor(sc: _Scene, sid: int, t: int, lid: int) -> str | None:
    return sc.source.get((sid, t, lid))


def _weighted_pick(counts: Counter, rng) -> int | None:
    if not counts:
        return None
    keys = sorted(counts)
    w = np.asarray([counts[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=w / w.sum()))]


def _drop(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    ids = _window(sc, ep)
    sid = ep.station_id

    def actor(m, lid):
        return _actor(sc, sid, sc.msgs[m]["t_gen_ms"], lid)

    def vis(m, lid):
        return sc.visible.get((sid, sc.msgs[m]["t_gen_ms"], actor(m, lid)), 0.0)

    thr = cfg.drop.stealthy_visible_frac
    lid = None
    if ep.variant == Variant.NAIVE:
        for m in ids:  # the nearest real object at the first message that has one
            near = [(math.hypot(o["dx"], o["dy"]), k) for k, o in sc.objs[m].items()
                    if actor(m, k) is not None]  # fmt: skip
            if near:
                lid = min(near)[1]
                break
    else:  # the real object most often seen poorly by the sender during the episode
        poor = Counter(k for m in ids for k in sc.objs[m]
                       if actor(m, k) is not None and vis(m, k) < thr)  # fmt: skip
        lid = _weighted_pick(poor, rng)
    if lid is None:
        return
    for m in _target_messages(sc, ids, lid):
        visible = vis(m, lid)
        if ep.variant == Variant.STEALTHY and visible >= thr:
            continue
        if len(sc.objs[m]) - 1 < sc.n_min or actor(m, lid) is None:
            continue
        o = sc.objs[m].pop(lid)
        params = {"range_m": round(math.hypot(o["dx"], o["dy"]), 3),
                  "visible_frac": round(float(visible), 3)}  # fmt: skip
        log.add(ep, "drop", m, lid, actor(m, lid), params)


def _bias_offset(b_max: float, ramp: float, tau: float) -> tuple[float, float]:
    """Bias (m/s) and its integral (m) tau seconds after onset for a ramp-limited bias."""
    if ramp <= 0:
        return b_max, b_max * tau
    t_r = b_max / ramp
    if tau <= t_r:
        return ramp * tau, 0.5 * ramp * tau * tau
    return b_max, 0.5 * ramp * t_r * t_r + b_max * (tau - t_r)


def _bias_room(v: np.ndarray, u: np.ndarray, speed_cap: float) -> float:
    """Largest b >= 0 with |v + b u| <= speed_cap (|u| = 1, |v| <= speed_cap)."""
    vu = float(np.dot(v, u))
    return max(0.0, -vu + math.sqrt(max(vu * vu - float(np.dot(v, v)) + speed_cap**2, 0.0)))


def _vel_tamper(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    ids = _window(sc, ep)
    lid = _weighted_pick(Counter(k for m in ids for k, o in sc.objs[m].items()
                                 if o["vx"] is not None), rng)  # fmt: skip
    if lid is None:
        return
    targets = [m for m in _target_messages(sc, ids, lid) if sc.objs[m][lid]["vx"] is not None]
    vt, lim = cfg.vel_tamper, cfg.classes
    sid = ep.station_id
    o0 = sc.objs[targets[0]][lid]
    key = CLASS_KEYS.get(o0["cls"], "car")
    vmax = lim.speed_m_s[key]
    if ep.variant == Variant.NAIVE:
        mode = vt.naive_modes[int(rng.integers(len(vt.naive_modes)))]
        factor = 2.0 if mode == "double" else -1.0
    else:
        mode, factor = "bias", None
        speed0 = math.hypot(o0["vx"], o0["vy"])
        if speed0 > 0.5:
            u = np.array([o0["vx"], o0["vy"]]) / speed0
        else:
            a = float(rng.uniform(-math.pi, math.pi))
            u = np.array([math.cos(a), math.sin(a)])
        mag = float(rng.uniform(*vt.stealthy_bias_m_s))
        signs = [sg for sg, ok in ((1.0, speed0 + mag <= vmax), (-1.0, speed0 - mag >= 0.0)) if ok]
        sign = signs[int(rng.integers(len(signs)))] if signs else 1.0
        u = sign * u
        ramp = vt.stealthy_ramp_frac * lim.accel_m_s2[key]
        t_first = sc.msgs[targets[0]]["t_gen_ms"]
    for m in targets:
        o = sc.objs[m][lid]
        t = sc.msgs[m]["t_gen_ms"]
        v = np.array([o["vx"], o["vy"]])
        if factor is not None:
            v_new, off = factor * v, np.zeros(2)
        else:
            b, integral = _bias_offset(mag, ramp, (t - t_first) / 1000.0)
            b = min(b, _bias_room(v, u, max(vmax, float(np.hypot(*v)))))
            v_new, off = v + b * u, integral * u
        vx, vy = quantise_velocity(float(v_new[0])), quantise_velocity(float(v_new[1]))
        dx, dy = quantise_position(o["dx"] + off[0]), quantise_position(o["dy"] + off[1])
        dvx, dvy = round(vx - o["vx"], 2), round(vy - o["vy"], 2)
        ox, oy = round(dx - o["dx"], 2), round(dy - o["dy"], 2)
        if dvx == 0 and dvy == 0 and ox == 0 and oy == 0:
            continue
        o.update(vx=vx, vy=vy, dx=dx, dy=dy)
        params = {"mode": mode, "dvx_m_s": dvx, "dvy_m_s": dvy,
                  "magnitude_m_s": round(math.hypot(dvx, dvy), 3)}  # fmt: skip
        if factor is None:
            params.update(offset_x_m=ox, offset_y_m=oy, bias_m_s=round(mag, 4))
        log.add(ep, "modify", m, lid, _actor(sc, sid, t, lid), params)


CLASS_DIMS = {"pedestrian": (0.5, 0.5), "cyclist": (1.6, 0.65), "car": (4.5, 1.8),
              "truck_bus": (12.0, 2.5)}  # fmt: skip


def _conform(sc: _Scene, sid: int, m: str, lid: int, row: dict, cls: int, rng) -> None:
    """Make row carry exactly the genuine null pattern of class cls."""
    present = dict(zip(NULLABLE_OBJECT_COLUMNS, sc.patterns[cls], strict=True))
    for c in NULLABLE_OBJECT_COLUMNS:
        if not present[c]:
            row[c] = None
    if (present["vx"] and row["vx"] is None) or (present["vy"] and row["vy"] is None):
        v = _finite_velocity(sc, sid, m, lid)
        row["vx"], row["vy"] = quantise_velocity(v[0]), quantise_velocity(v[1])
    if (present["sigma_vx"] and row["sigma_vx"] is None) or (
        present["sigma_vy"] and row["sigma_vy"] is None
    ):
        sig = _sample_sigmas(sc, sid, cls, rng)
        row["sigma_vx"], row["sigma_vy"] = (quantise_sigma(sig["sigma_vx"]),
                                            quantise_sigma(sig["sigma_vy"]))  # fmt: skip
    length, width = CLASS_DIMS[CLASS_KEYS[cls]]
    for c, value in (("ax", 0.0), ("ay", 0.0), ("length", length), ("width", width)):
        if present[c] and row[c] is None:
            row[c] = value


def _finite_velocity(sc: _Scene, sid: int, m: str, lid: int) -> tuple[float, float]:
    """Velocity from the object's previous genuine report by the same sender (0 if none)."""
    ids = sc.by_station[sid]
    i = ids.index(m)
    cur, h = sc.genuine[m].get(lid), sc.msgs[m]
    for prev in reversed(ids[max(0, i - 20):i]):
        o = sc.genuine[prev].get(lid)
        if o is not None and cur is not None:
            hp = sc.msgs[prev]
            dt = (h["t_gen_ms"] - hp["t_gen_ms"]) / 1000.0
            return ((h["ref_x"] + cur["dx"] - hp["ref_x"] - o["dx"]) / dt,
                    (h["ref_y"] + cur["dy"] - hp["ref_y"] - o["dy"]) / dt)  # fmt: skip
    return 0.0, 0.0


def _class_flip(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    ids = _window(sc, ep)
    flip = cfg.class_flip
    names = flip.naive_pair if ep.variant == Variant.NAIVE else flip.stealthy_pair
    code = {v: k for k, v in CLASS_KEYS.items()}
    a, b = code[names[0]], code[names[1]]
    lid = _weighted_pick(Counter(k for m in ids for k, o in sc.objs[m].items()
                                 if o["cls"] in (a, b)), rng)  # fmt: skip
    if lid is None:
        return
    sid = ep.station_id
    conf = None
    for m in _target_messages(sc, ids, lid):
        o = sc.objs[m][lid]
        if o["cls"] not in (a, b):
            continue
        old, new = o["cls"], (b if o["cls"] == a else a)
        if ep.variant == Variant.STEALTHY and conf is None:  # a plausible confidence for `new`
            conf = float(_sample_sigmas(sc, sid, new, rng)["cls_conf"])
        o["cls"] = new
        if conf is not None:
            o["cls_conf"] = conf
        _conform(sc, sid, m, lid, o, new, rng)
        t = sc.msgs[m]["t_gen_ms"]
        params = {"from_cls": int(old), "to_cls": int(new), "cls_conf": o["cls_conf"]}
        log.add(ep, "modify", m, lid, _actor(sc, sid, t, lid), params)


def _replay(sc: _Scene, ep: Episode, cfg: AttackConfig, rng, log: _Log) -> None:
    sid = ep.station_id
    ids = _window(sc, ep)
    lo, hi = (round(d * 1000 / STEP_MS) for d in cfg.replay.delay_s)
    delay = int(rng.integers(lo, hi + 1)) * STEP_MS
    all_ids = sc.by_station[sid]
    times = [sc.msgs[m]["t_gen_ms"] for m in all_ids]
    for m in ids:
        h = sc.msgs[m]
        t = h["t_gen_ms"]
        j = bisect_left(times, t - delay + 1) - 1  # latest message at least `delay` old
        if j < 0:
            continue
        old_id = all_ids[j]
        ho = sc.msgs[old_id]
        t_old = ho["t_gen_ms"]
        new: dict[int, dict] = {}
        for lid, o in sc.genuine[old_id].items():
            r = dict(o)
            r["msg_id"] = m
            r["dx"] = quantise_position(ho["ref_x"] + o["dx"] - h["ref_x"])
            r["dy"] = quantise_position(ho["ref_y"] + o["dy"] - h["ref_y"])
            if ep.variant == Variant.STEALTHY:  # old states presented as fresh
                r["t_meas_ms"] = t
                r["age_ms"] = o["age_ms"] + (t - t_old)
            new[lid] = r
        cur = sc.objs[m]
        common = {"source_msg_id": old_id, "delay_ms": int(t - t_old)}
        for lid in sorted(set(cur) | set(new)):
            if lid in cur and lid not in new:
                log.add(ep, "drop", m, lid, _actor(sc, sid, t, lid), dict(common))
            elif lid in new and lid not in cur:
                log.add(ep, "add", m, lid, _actor(sc, sid, t_old, lid), dict(common))
            elif new[lid] != cur[lid]:
                shift = math.hypot(new[lid]["dx"] - cur[lid]["dx"], new[lid]["dy"] - cur[lid]["dy"])
                log.add(ep, "modify", m, lid, _actor(sc, sid, t, lid),
                        {**common, "magnitude_m": round(shift, 3)})  # fmt: skip
        sc.objs[m] = new


HANDLERS = {
    AttackType.GHOST: _ghost,
    AttackType.POS_OFFSET: _pos_offset,
    AttackType.DROP: _drop,
    AttackType.VEL_TAMPER: _vel_tamper,
    AttackType.CLASS_FLIP: _class_flip,
    AttackType.REPLAY: _replay,
}


# --------------------------------------------------------------------- entry point


def attacker_windows(truth_actors: pa.Table, msgs: pa.Table) -> dict[int, tuple[int, int]]:
    """Recorded CPM window [first, last t_gen_ms] of every attacker station that transmits."""
    mask = truth_actors["is_attacker"].to_numpy(zero_copy_only=False)
    sids = truth_actors["station_id"].to_numpy(zero_copy_only=False)
    attackers = {int(s) for s, a in zip(sids, mask, strict=True) if a and s is not None}
    windows: dict[int, tuple[int, int]] = {}
    for s, t in zip(msgs["station_id"].to_pylist(), msgs["t_gen_ms"].to_pylist(), strict=True):
        if s in attackers:
            lo, hi = windows.get(s, (t, t))
            windows[s] = (min(lo, t), max(hi, t))
    return windows


def _empty_log() -> pa.Table:
    return SCHEMAS["injection_log"].empty_table()


def inject(
    tx_tables: dict[str, pa.Table],
    truth_tables: dict[str, pa.Table],
    cfg: AttackConfig,
    rng: np.random.Generator,
    *,
    lanes: dict[str, Lane] | None = None,
    cpm_cfg: CpmConfig | None = None,
    stats: dict | None = None,
) -> tuple[dict[str, pa.Table], pa.Table]:
    """Apply the configured attacks to the attackers' transmitted CPMs.

    tx_tables: cpm_messages_tx, cpm_objects_tx and sensors (other tables pass through).
    truth_tables: truth_actors and observer_tracks (sensors is also accepted here).
    lanes: passenger lanes for stealthy ghosts; by default read with sumolib from the network
    named by the run_id. cpm_cfg: ETSI inclusion thresholds (default configs/channel).
    stats: if a dict is given, it is filled with episode and edit counts.
    """
    msgs_t = tx_tables["cpm_messages_tx"]
    windows = attacker_windows(truth_tables["truth_actors"], msgs_t)
    episodes, skipped = schedule_episodes(windows, cfg, rng)
    out = dict(tx_tables)
    if stats is not None:
        stats.update(attackers=len(windows), episodes=len(episodes), episodes_skipped=skipped)
    if not episodes:
        if stats is not None:
            stats.update(edits={}, episodes_without_edits=0, episode_types={})
        return out, _empty_log()
    run_id = msgs_t["run_id"][0].as_py()
    cpm_cfg = cpm_cfg or load_messages_config().cpm
    lanes_fn = (lambda: lanes) if lanes is not None else (lambda: lanes_for_run(run_id))
    sc = _scene(run_id, tx_tables, truth_tables, cpm_cfg, lanes_fn)
    log = _Log(run_id)
    for ep in episodes:
        HANDLERS[AttackType(ep.attack_type)](sc, ep, cfg, rng, log)
    order = {m: i for i, m in enumerate(msgs_t["msg_id"].to_pylist())}
    for m, h in sc.msgs.items():
        h["n_objects"] = len(sc.objs[m])
    msgs_rows = sorted(sc.msgs.values(), key=lambda r: order[r["msg_id"]])
    obj_rows = [sc.objs[r["msg_id"]][lid] for r in msgs_rows
                for lid in sorted(sc.objs[r["msg_id"]])]  # fmt: skip
    for name, rows in (("cpm_messages_tx", msgs_rows), ("cpm_objects_tx", obj_rows)):
        schema = SCHEMAS[name]
        out[name] = pa.table({f.name: pa.array([r[f.name] for r in rows], type=f.type)
                              for f in schema}, schema=schema)  # fmt: skip
    log_table = log.table()
    for name, table in (*((n, out[n]) for n in ("cpm_messages_tx", "cpm_objects_tx")),
                        ("injection_log", log_table)):  # fmt: skip
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    if stats is not None:
        edits = Counter((r["attack_type"], r["variant"], r["op"]) for r in log.rows)
        with_edits = {r["episode_id"] for r in log.rows}
        stats.update(
            edits={f"{a}/{v}/{o}": n for (a, v, o), n in sorted(edits.items())},
            episode_types=dict(sorted(Counter(f"{e.attack_type}/{e.variant}" for e in episodes)
                                      .items())),  # fmt: skip
            episodes_without_edits=sum(e.episode_id not in with_edits for e in episodes),
            n_objects_max_genuine=sc.n_max,
        )
    return out, log_table


# --------------------------------------------------------------------- pipeline


def run_id_for(cfg, suite, tcfg, mcfg, acfg) -> str:
    digest = config_hash({"scenario": cfg, "suite": suite.config, "types": suite.types,
                          "tracker": tcfg, "messages": mcfg, "attacks": acfg})  # fmt: skip
    return f"{cfg.network}-{digest[:8]}-s{cfg.seed}"


def generate(
    cfg: ScenarioConfig,
    suite: SensorSuite,
    tcfg: TrackerConfig,
    mcfg: MessagesConfig,
    acfg: AttackConfig,
    out_dir: str | Path,
) -> tuple[Path, dict]:
    """Honest run (exfmd.sim.cpm.generate) plus attacks, written under a new run_id."""
    from exfmd.sim import cpm

    with tempfile.TemporaryDirectory(prefix="exfmd-honest-") as work:
        honest_dir, summary = cpm.generate(cfg, suite, tcfg, mcfg, work)
        tables = {p.stem: pq.read_table(p) for p in sorted(Path(honest_dir).glob("*.parquet"))}
        static_map = json.loads((Path(honest_dir) / "static_map.geojson").read_text("utf-8"))
    run_id = run_id_for(cfg, suite, tcfg, mcfg, acfg)
    for name, t in tables.items():
        if "run_id" in t.column_names:
            i = t.schema.get_field_index("run_id")
            column = pa.array([run_id] * len(t), pa.string())
            tables[name] = t.set_column(i, t.schema.field(i), column)
    lanes = load_lanes(str(cfg.net_file))
    stats: dict = {}
    tx, log = inject(tables, tables, acfg, attack_rng(cfg.seed), lanes=lanes, cpm_cfg=mcfg.cpm,
                     stats=stats)  # fmt: skip
    tables.update(tx)
    tables["injection_log"] = log
    tables.pop("static_map", None)
    run_dir = Path(out_dir) / "runs" / run_id
    contract_io.write_run(run_dir, tables, static_map)
    summary = {**summary, "run_id": run_id, "honest_run_id": summary["run_id"], "attacks": stats}
    return run_dir, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/scenarios/<name>.yaml")
    parser.add_argument("--attacks", default=str(ATTACK_CONFIG_DIR / "attacks_mvp.yaml"))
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
    run_dir, summary = generate(cfg, suite, load_tracker_config(args.tracker), mcfg,
                                load_attack_config(args.attacks), args.out)  # fmt: skip
    print(f"run_dir: {run_dir}")
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
