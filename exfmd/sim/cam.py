"""Ego localisation error and CAM generation (Member 1, task M1-4).

Pure functions over contract tables; configuration in configs/channel/messages.yaml.

Localisation: every equipped station (cpm_sender, cam_only, rsu) carries a 2-D bias b(t)
that follows a stationary AR(1) process per axis,
    b_k = phi_k b_(k-1) + sqrt(1 - phi_k^2) sigma e_k,   phi_k = exp(-dt_k / tau),
with b_0 ~ N(0, sigma^2) and e_k ~ N(0, 1). The station's believed position is
true position + b. It is used for the CAM position and the CPM reference position, and
sigma is declared as sigma_pos / ref_sigma.

CAM (for cpm_sender and cam_only stations), checked on every truth step (100 ms):
generated for a station's first step, then when, since its last CAM, the believed position
moved more than position_m, the speed changed more than speed_m_s, the heading changed more
than heading_deg, or t_gen_cam_max_ms elapsed. Successive CAMs are at least
t_gen_cam_min_ms apart. Position uses the contract position grid, speed the velocity grid,
heading the heading grid; length and width are the truth dimensions.

Randomness: one Generator, consumed only by the localisation bias, in the order
(station_id ascending, t_ms ascending), two normals per step (x then y).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa

from exfmd.contract.config import load_config
from exfmd.contract.enums import StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import (
    quantise_heading,
    quantise_position,
    quantise_sigma,
    quantise_velocity,
    wrap_angle,
)
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import REPO_ROOT

MESSAGES_CONFIG = REPO_ROOT / "configs" / "channel" / "messages.yaml"
MESSAGES_STREAM = 4  # SeedSequence child index (truth.py uses 0-2, sensing 3)
EQUIPPED = (StationRole.CPM_SENDER, StationRole.CAM_ONLY, StationRole.RSU)


@dataclass(frozen=True)
class LocalisationConfig:
    loc_sigma_m: float = 0.5
    loc_tau_s: float = 10.0

    def __post_init__(self) -> None:
        if self.loc_sigma_m <= 0 or self.loc_tau_s <= 0:
            raise ValueError("loc_sigma_m and loc_tau_s must be positive")


@dataclass(frozen=True)
class CpmConfig:
    t_gen_cpm_min_ms: int = 100
    t_gen_cpm_max_ms: int = 1000
    sensor_info_period_ms: int = 1000
    vehicle_position_m: float = 4.0
    vehicle_speed_m_s: float = 0.5
    vehicle_heading_deg: float = 4.0
    vehicle_max_age_ms: int = 1000
    vru_group_ms: int = 500

    def __post_init__(self) -> None:
        if not 0 < self.t_gen_cpm_min_ms <= self.t_gen_cpm_max_ms:
            raise ValueError("need 0 < t_gen_cpm_min_ms <= t_gen_cpm_max_ms")
        if self.sensor_info_period_ms > self.t_gen_cpm_max_ms:
            raise ValueError("sensor_info_period_ms must not exceed t_gen_cpm_max_ms")


@dataclass(frozen=True)
class CamConfig:
    t_gen_cam_min_ms: int = 100
    t_gen_cam_max_ms: int = 1000
    position_m: float = 4.0
    speed_m_s: float = 0.5
    heading_deg: float = 4.0

    def __post_init__(self) -> None:
        if not 0 < self.t_gen_cam_min_ms <= self.t_gen_cam_max_ms:
            raise ValueError("need 0 < t_gen_cam_min_ms <= t_gen_cam_max_ms")


@dataclass(frozen=True)
class MessagesConfig:
    localisation: LocalisationConfig = field(default_factory=LocalisationConfig)
    cpm: CpmConfig = field(default_factory=CpmConfig)
    cam: CamConfig = field(default_factory=CamConfig)


def load_messages_config(path: str | Path = MESSAGES_CONFIG) -> MessagesConfig:
    return load_config(path, MessagesConfig)


def messages_rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed).spawn(MESSAGES_STREAM + 1)[-1])


@dataclass(frozen=True)
class StationPoses:
    """True pose and localisation bias of every equipped station, by station_id.

    Arrays per station are sorted by t_ms: t, x, y, heading, speed, length, width, cls, bx, by.
    """

    role: dict[int, str]
    pose: dict[int, dict[str, np.ndarray]]


def station_poses(
    truth: pa.Table, cfg: LocalisationConfig, rng: np.random.Generator
) -> StationPoses:
    """Extract equipped stations from truth_actors and draw their localisation bias."""
    cols = ("t_ms", "x", "y", "heading", "speed", "length", "width", "cls")
    sid = truth["station_id"].to_numpy(zero_copy_only=False)
    role = np.asarray(truth["role"].to_pylist(), dtype=object)
    mask = np.isin(role, [str(r) for r in EQUIPPED]) & ~np.isnan(sid.astype(float))
    data = {c: truth[c].to_numpy(zero_copy_only=False)[mask] for c in cols}
    sid, role = sid[mask].astype(np.int64), role[mask]
    roles: dict[int, str] = {}
    poses: dict[int, dict[str, np.ndarray]] = {}
    for s in np.unique(sid):
        idx = np.flatnonzero(sid == s)
        idx = idx[np.argsort(data["t_ms"][idx], kind="stable")]
        if len(set(role[idx])) != 1:
            raise ValueError(f"station {s} changes role")
        roles[int(s)] = str(role[idx[0]])
        p = {("t" if c == "t_ms" else c): data[c][idx] for c in cols}
        p["bx"], p["by"] = _ar1_bias(p["t"], cfg, rng)
        poses[int(s)] = p
    return StationPoses(roles, poses)


def _ar1_bias(t_ms: np.ndarray, cfg: LocalisationConfig, rng: np.random.Generator):
    n = len(t_ms)
    e = rng.standard_normal((n, 2))
    b = np.empty((n, 2))
    b[0] = cfg.loc_sigma_m * e[0]
    if n > 1:
        phi = np.exp(-np.diff(t_ms) / 1000.0 / cfg.loc_tau_s)
        for k in range(1, n):
            b[k] = phi[k - 1] * b[k - 1] + math.sqrt(1.0 - phi[k - 1] ** 2) * cfg.loc_sigma_m * e[k]
    return b[:, 0], b[:, 1]


def _heading_change_deg(a: float, b: float) -> float:
    return abs(math.degrees(wrap_angle(a - b)))


def build_cams(
    run_id: str, poses: StationPoses, cfg: CamConfig, loc: LocalisationConfig
) -> pa.Table:
    """cams_tx for every cpm_sender and cam_only station."""
    rows: dict[str, list] = {f.name: [] for f in SCHEMAS["cams_tx"]}
    sigma_pos = quantise_sigma(loc.loc_sigma_m)
    for sid in sorted(poses.pose):
        if poses.role[sid] not in (StationRole.CPM_SENDER, StationRole.CAM_ONLY):
            continue
        p = poses.pose[sid]
        last = None  # (t, x, y, speed, heading) of the last CAM, believed values
        for k, t in enumerate(p["t"].tolist()):
            x, y = p["x"][k] + p["bx"][k], p["y"][k] + p["by"][k]
            speed, heading = float(p["speed"][k]), float(p["heading"][k])
            if last is not None:
                dt = t - last[0]
                if dt < cfg.t_gen_cam_min_ms:
                    continue
                due = (
                    dt >= cfg.t_gen_cam_max_ms
                    or math.hypot(x - last[1], y - last[2]) > cfg.position_m
                    or abs(speed - last[3]) > cfg.speed_m_s
                    or _heading_change_deg(heading, last[4]) > cfg.heading_deg
                )
                if not due:
                    continue
            last = (t, x, y, speed, heading)
            rows["run_id"].append(run_id)
            rows["station_id"].append(sid)
            rows["t_gen_ms"].append(int(t))
            rows["x"].append(quantise_position(float(x)))
            rows["y"].append(quantise_position(float(y)))
            rows["heading"].append(quantise_heading(heading))
            rows["speed"].append(quantise_velocity(speed))
            rows["sigma_pos"].append(sigma_pos)
            rows["length"].append(float(p["length"][k]))
            rows["width"].append(float(p["width"][k]))
            rows["cls"].append(int(p["cls"][k]))
    table = pa.table(rows, schema=SCHEMAS["cams_tx"])
    errors = validate_table("cams_tx", table)
    if errors:
        raise ValueError("\n".join(errors))
    return table
