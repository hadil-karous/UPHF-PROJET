"""Receiver-side constant-velocity Kalman innovations and one-sided CUSUM."""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import yaml
from scipy.special import gammaincc

from exfmd.contract.enums import ObjectClass


@dataclass
class Track:
    time_ms: int
    mean: np.ndarray
    covariance: np.ndarray
    updates: int = 0
    cusum: float = 0.0


def measurement(row, ref_sigma):
    sx, sy = row["sigma_x"], row["sigma_y"]
    xy = sx * sy * row["rho_xy"]
    values = [row["x"], row["y"]]
    variance = [sx**2 + ref_sigma**2, sy**2 + ref_sigma**2]
    if all(row[k] is not None for k in ("vx", "vy", "sigma_vx", "sigma_vy")):
        values.extend([row["vx"], row["vy"]])
        variance.extend([row["sigma_vx"] ** 2, row["sigma_vy"] ** 2])
    noise = np.diag(variance)
    noise[0, 1] = noise[1, 0] = xy
    return np.asarray(values), noise


class Temporal:
    def __init__(self, params=None):
        params = params or {}
        default = Path(__file__).resolve().parents[2] / "configs/detect/l2.yaml"
        with Path(params.get("l2_config", default)).open(encoding="utf8") as file:
            cfg = yaml.safe_load(file)
        cfg.update({k: params[k] for k in cfg.keys() & params.keys()})
        self.accel = {c.value: cfg["accel_sigma"][c.name.lower()] for c in ObjectClass}
        self.initial_v = cfg["initial_velocity_sigma"]
        self.reset_ms, self.alpha, self.drift, self.h = (
            cfg[k] for k in ("reset_ms", "alpha", "drift", "h")
        )
        if not (
            0 < self.alpha < 1
            and self.h > 0
            and self.drift >= 0
            and self.reset_ms > 0
            and self.initial_v > 0
            and min(self.accel.values()) >= 0
        ):
            raise ValueError("Invalid L2 configuration")
        self.tracks = {}

    def update(self, row, ref_sigma):
        key = (row["receiver_id"], row["sender_id"], row["local_object_id"])
        t = row["t_meas_ms"]
        track = self.tracks.get(key)
        z, noise = measurement(row, ref_sigma)
        dim = len(z)
        if track is None or t - track.time_ms > self.reset_ms:
            mean = np.zeros(4)
            mean[:dim] = z
            cov = np.eye(4) * self.initial_v**2
            cov[:dim, :dim] = noise
            self.tracks[key] = Track(t, mean, cov)
            return None, None, 0.0, 0
        if t <= track.time_ms:
            # L1 already scores this report. Do not update a newer state with stale data.
            return None, None, track.cusum, track.updates
        dt = (t - track.time_ms) / 1000.0
        transition = np.eye(4)
        transition[0, 2] = transition[1, 3] = dt
        drive = np.vstack((np.eye(2) * (dt**2 / 2), np.eye(2) * dt))
        pred = transition @ track.mean
        cov = transition @ track.covariance @ transition.T + self.accel[row["cls"]] ** 2 * (
            drive @ drive.T
        )
        innovation = z - pred[:dim]
        system = cov[:dim, :dim] + noise
        gain = np.linalg.solve(system, cov[:dim, :]).T
        nis = max(0.0, float(innovation @ np.linalg.solve(system, innovation)))
        prob = float(gammaincc(dim / 2, nis / 2))
        # Joseph form preserves symmetry and positive semidefiniteness after long runs.
        residual = np.eye(4)
        residual[:, :dim] -= gain
        posterior = residual @ cov @ residual.T + gain @ noise @ gain.T
        g = max(0.0, track.cusum + nis / dim - 1.0 - self.drift)
        self.tracks[key] = Track(
            t, pred + gain @ innovation, (posterior + posterior.T) / 2, track.updates + 1, g
        )
        return nis, prob, g, track.updates + 1


def run_plaus_nis(view, params=None):
    from .plausibility import L1_SCHEMA, l1_rows

    temporal = Temporal(params)
    fields = [
        pa.field("ev_l2_" + key, dtype)
        for key, dtype in (
            ("nis", pa.float64()),
            ("nis_logp", pa.float64()),
            ("cusum", pa.float64()),
            ("n_updates", pa.int64()),
        )
    ]
    rows = []
    for event, claim, row in l1_rows(view, params):
        nis, p, g, updates = temporal.update(claim, event.header["ref_sigma"])
        logp = None if p is None else math.log10(max(p, 1e-300))
        # Each temporal component equals 0.5 at its configured decision boundary.
        severity = max(g / temporal.h, 0.0 if logp is None else logp / math.log10(temporal.alpha))
        rows.append(
            row
            | dict(
                method="plaus_nis",
                score=max(row["score"], severity / (1 + severity)),
                decision=row["decision"]
                or (p is not None and p < temporal.alpha)
                or g > temporal.h,
                ev_l2_nis=nis,
                ev_l2_nis_logp=logp,
                ev_l2_cusum=g,
                ev_l2_n_updates=updates,
            )
        )
    return pa.Table.from_pylist(rows, schema=pa.schema([*L1_SCHEMA, *fields]))
