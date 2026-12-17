"""Per-observer multi-object tracker (Member 1, task M1-3).

Turns sensor_detections into confirmed local tracks with covariance, per observing station.

    python -m exfmd.sim.tracker --config configs/scenarios/gyrovia_default.yaml \
        --out datasets/dev/tracks/

Model (state [x, y, vx, vy] in W, SI units):
- Constant velocity. Process noise is the discretised white-acceleration model
  Q = s^2 [[dt^4/4 I, dt^3/2 I], [dt^3/2 I, dt^2 I]], with s = accel_sigma of the track's
  current majority class.
- Measurement z = (x, y) with R built from the detection's sigma_x, sigma_y and rho_xy.
- Covariance update in Joseph form.

Per station step (100 ms, aligned to t_ms):
1. Predict every track to t.
2. For each of the station's sensors in turn (sequential multi-sensor update): gate track and
   detection pairs with squared Mahalanobis distance d2 <= chi2(2).ppf(gate_prob), assign with
   scipy.optimize.linear_sum_assignment on the cost d2 + ln det S, and update the matched
   tracks. Each unmatched detection starts a tentative track immediately, so the next sensor's
   detection of the same new object joins it instead of creating a duplicate. A single
   assignment over the step's detections from all sensors would allow one detection per
   track and turn every radar + camera pair into two tracks.
3. M-of-N confirmation on steps with an update (default 3 of 5). A tentative track that is
   not confirmed within N steps is deleted. Any track is deleted after max_missed_ms without
   an update or when its larger position sigma exceeds max_pos_sigma_m.
4. Output only confirmed tracks: local_object_id is a per-station uint16 counter assigned at
   confirmation (it wraps at 65536 and skips IDs still in use). cls is the majority vote of
   the associated detections, and cls_conf is the vote share. age_ms counts from
   confirmation. vx and vy (and their sigmas) are null until velocity_min_updates updates.
   source_actor_id (truth only) is the most frequent source over the last source_window
   associated detections, null when clutter is the most frequent. Ties go to the most recent.

The tracker draws no random numbers. Its Generator argument is accepted for interface
symmetry but is not consumed, so the output is a deterministic function of the detections.

Diagnostics (returned in the run summary): NIS of matched updates on confirmed tracks with
KS tests against chi2(2), ID switches, fragmentation, false tracks, and counts.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field, replace
from pathlib import Path

import exfmd.contract.io as contract_io  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa
from scipy import stats
from scipy.optimize import linear_sum_assignment

from exfmd.contract.config import config_hash, load_config
from exfmd.contract.enums import ObjectClass
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import ScenarioConfig, load_scenario
from exfmd.sim.sensors import (
    CLASS_NAMES,
    SENSOR_CONFIG_DIR,
    SensorSuite,
    load_suite,
    load_suite_with,
    sense,
    sensing_rng,
)

TRACKER_CONFIG = SENSOR_CONFIG_DIR / "tracker.yaml"
STEP_MS = 100
_FORBIDDEN = 1e9  # cost of a gated-out pair
_N_CLS = max(int(c) for c in ObjectClass) + 1


@dataclass(frozen=True)
class TrackerConfig:
    accel_sigma: dict[str, float]
    init_speed_sigma: dict[str, float]
    gate_prob: float = 0.99
    confirm_m: int = 3
    confirm_n: int = 5
    max_missed_ms: int = 1000
    max_pos_sigma_m: float = 10.0
    velocity_min_updates: int = 2
    source_window: int = 5
    merge_gate_prob: float = 0.95

    def __post_init__(self) -> None:
        for name in ("accel_sigma", "init_speed_sigma"):
            values = getattr(self, name)
            if set(values) != set(CLASS_NAMES) or min(values.values()) <= 0:
                raise ValueError(f"{name} must give a positive value for every class")
        if not 0 < self.gate_prob < 1 or not 0 < self.merge_gate_prob < 1:
            raise ValueError("gate_prob and merge_gate_prob must be in (0, 1)")
        if not 1 <= self.confirm_m <= self.confirm_n <= 16:
            raise ValueError("need 1 <= confirm_m <= confirm_n <= 16")
        if self.max_missed_ms <= 0 or self.max_pos_sigma_m <= 0 or self.source_window < 1:
            raise ValueError("max_missed_ms, max_pos_sigma_m and source_window must be positive")
        if self.velocity_min_updates < 1:
            raise ValueError("velocity_min_updates must be at least 1")

    @property
    def gate(self) -> float:
        return float(stats.chi2.ppf(self.gate_prob, df=2))

    @property
    def merge_gate(self) -> float:
        return float(stats.chi2.ppf(self.merge_gate_prob, df=4))


def load_tracker_config(path: str | Path = TRACKER_CONFIG) -> TrackerConfig:
    return load_config(path, TrackerConfig)


def _per_class(values: dict[str, float]) -> np.ndarray:
    """Lookup table indexed by ObjectClass. Unknown (0) uses the largest value."""
    arr = np.full(_N_CLS, max(values.values()))
    for name, value in values.items():
        arr[int(CLASS_NAMES[name])] = value
    return arr


def _q_matrices(dt: float, accel: np.ndarray) -> np.ndarray:
    """Discretised white-acceleration Q for each sigma in `accel` -> (n, 4, 4)."""
    a, b, c = dt**4 / 4.0, dt**3 / 2.0, dt**2
    base = np.array([[a, 0, b, 0], [0, a, 0, b], [b, 0, c, 0], [0, b, 0, c]])
    return (accel**2)[:, None, None] * base[None]


def _inv2(m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Inverse and determinant of a stack of 2x2 matrices."""
    det = m[..., 0, 0] * m[..., 1, 1] - m[..., 0, 1] * m[..., 1, 0]
    inv = np.empty_like(m)
    inv[..., 0, 0] = m[..., 1, 1]
    inv[..., 1, 1] = m[..., 0, 0]
    inv[..., 0, 1] = -m[..., 0, 1]
    inv[..., 1, 0] = -m[..., 1, 0]
    return inv / det[..., None, None], det


@dataclass
class _Detections:
    """Detections of one station at one step and one sensor."""

    z: np.ndarray  # (D, 2)
    r: np.ndarray  # (D, 2, 2)
    cls: np.ndarray  # (D,)
    source: list  # (D,) actor ID or None


@dataclass
class _Tracks:
    """All live tracks of one station, stacked."""

    x: np.ndarray = field(default_factory=lambda: np.zeros((0, 4)))
    p: np.ndarray = field(default_factory=lambda: np.zeros((0, 4, 4)))
    uid: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    n_updates: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    window: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    age_steps: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    confirmed: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    local_id: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    t_confirmed: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    last_update: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    hit: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))
    votes: np.ndarray = field(default_factory=lambda: np.zeros((0, _N_CLS), dtype=np.int64))
    sources: list = field(default_factory=list)

    _ARRAYS = ("x", "p", "uid", "n_updates", "window", "age_steps", "confirmed", "local_id",
               "t_confirmed", "last_update", "hit", "votes")  # fmt: skip

    def __len__(self) -> int:
        return len(self.uid)

    def keep(self, mask: np.ndarray) -> None:
        for name in self._ARRAYS:
            setattr(self, name, getattr(self, name)[mask])
        self.sources = [s for s, k in zip(self.sources, mask, strict=True) if k]

    def append(self, other: _Tracks) -> None:
        for name in self._ARRAYS:
            setattr(self, name, np.concatenate([getattr(self, name), getattr(other, name)]))
        self.sources.extend(other.sources)

    def cls(self) -> np.ndarray:
        """Majority class; ties go to the lowest class ID. Shape (T,)."""
        return np.argmax(self.votes, axis=1)


class StationTracker:
    """Tracker of one observing station."""

    def __init__(self, cfg: TrackerConfig):
        self.cfg = cfg
        self.tracks = _Tracks()
        self.accel = _per_class(cfg.accel_sigma)
        self.init_speed = _per_class(cfg.init_speed_sigma)
        self.gate = cfg.gate
        self.next_uid = 0
        self.next_local = 0
        self.t: int | None = None
        self.window_mask = (1 << cfg.confirm_n) - 1
        self.popcount = np.array([bin(i).count("1") for i in range(1 << cfg.confirm_n)])
        self.nis: list[float] = []
        self.merges = 0
        self.merges_distinct_actors = 0  # truth bookkeeping: both majority sources are
        # actors and they differ (a clutter-born track merged into a real one is not counted)

    # ----------------------------------------------------------------- filter steps
    def predict(self, t_ms: int) -> None:
        tr = self.tracks
        if self.t is not None and len(tr):
            dt = (t_ms - self.t) / 1000.0
            f = np.eye(4)
            f[0, 2] = f[1, 3] = dt
            tr.p = f @ tr.p @ f.T + _q_matrices(dt, self.accel[tr.cls()])
            tr.x = tr.x @ f.T
        self.t = t_ms
        tr.hit = np.zeros(len(tr), dtype=bool)

    def update_sensor(self, det: _Detections, t_ms: int) -> None:
        """Assign one sensor's detections, update matched tracks, start tracks for the rest."""
        tr = self.tracks
        n_t, n_d = len(tr), len(det.z)
        if n_d == 0:
            return
        matched_d = np.zeros(n_d, dtype=bool)
        if n_t:
            y = det.z[None, :, :] - tr.x[:, None, :2]  # (T, D, 2)
            s = tr.p[:, None, :2, :2] + det.r[None, :, :, :]  # (T, D, 2, 2)
            s_inv, s_det = _inv2(s)
            d2 = np.einsum("tdi,tdij,tdj->td", y, s_inv, y)
            cost = np.where(d2 <= self.gate, d2 + np.log(s_det), _FORBIDDEN)
            rows, cols = linear_sum_assignment(cost)
            ok = cost[rows, cols] < _FORBIDDEN
            rows, cols = rows[ok], cols[ok]
            if len(rows):
                self._update(rows, cols, det, d2[rows, cols], t_ms)
                matched_d[cols] = True
        new = np.flatnonzero(~matched_d)
        if len(new):
            self._birth(det, new, t_ms)

    def _update(self, rows, cols, det, d2, t_ms) -> None:
        tr = self.tracks
        p = tr.p[rows]  # (K, 4, 4)
        r = det.r[cols]
        y = det.z[cols] - tr.x[rows, :2]
        s_inv, _ = _inv2(p[:, :2, :2] + r)
        gain = p[:, :, :2] @ s_inv  # P H^T S^-1, (K, 4, 2)
        tr.x[rows] = tr.x[rows] + np.einsum("kij,kj->ki", gain, y)
        ikh = np.eye(4)[None] - np.concatenate([gain, np.zeros((len(rows), 4, 2))], axis=2)
        tr.p[rows] = ikh @ p @ ikh.transpose(0, 2, 1) + gain @ r @ gain.transpose(0, 2, 1)
        confirmed = tr.confirmed[rows]
        self.nis.extend(d2[confirmed].tolist())
        tr.n_updates[rows] += 1
        tr.hit[rows] = True
        tr.last_update[rows] = t_ms
        tr.votes[rows, det.cls[cols]] += 1
        for k, j in zip(rows, cols, strict=True):
            tr.sources[k].append(det.source[j])

    def _birth(self, det: _Detections, idx: np.ndarray, t_ms: int) -> None:
        n = len(idx)
        cls = det.cls[idx]
        x = np.zeros((n, 4))
        x[:, :2] = det.z[idx]
        p = np.zeros((n, 4, 4))
        p[:, :2, :2] = det.r[idx]
        v = self.init_speed[cls] ** 2
        p[:, 2, 2] = p[:, 3, 3] = v
        votes = np.zeros((n, _N_CLS), dtype=np.int64)
        votes[np.arange(n), cls] = 1
        uid = np.arange(self.next_uid, self.next_uid + n)
        self.next_uid += n
        window = self.cfg.source_window
        self.tracks.append(
            _Tracks(
                x=x, p=p, uid=uid,
                n_updates=np.ones(n, dtype=np.int64),
                window=np.zeros(n, dtype=np.int64), age_steps=np.zeros(n, dtype=np.int64),
                confirmed=np.zeros(n, dtype=bool), local_id=np.full(n, -1),
                t_confirmed=np.zeros(n, dtype=np.int64), last_update=np.full(n, t_ms),
                hit=np.ones(n, dtype=bool), votes=votes,
                sources=[deque([det.source[j]], maxlen=window) for j in idx],
            )
        )  # fmt: skip

    def end_step(self, t_ms: int) -> None:
        """M-of-N bookkeeping, confirmation and deletion."""
        self._merge_duplicates()
        tr = self.tracks
        cfg = self.cfg
        tr.window = ((tr.window << 1) | tr.hit.astype(np.int64)) & self.window_mask
        tr.age_steps += 1
        hits = self.popcount[tr.window]
        for k in np.flatnonzero(~tr.confirmed & (hits >= cfg.confirm_m)):
            tr.confirmed[k] = True
            tr.t_confirmed[k] = t_ms
            tr.local_id[k] = self._new_local_id()
        sig = np.sqrt(np.maximum(tr.p[:, 0, 0], tr.p[:, 1, 1]))
        stale = (t_ms - tr.last_update) >= cfg.max_missed_ms
        failed = ~tr.confirmed & (tr.age_steps >= cfg.confirm_n)
        tr.keep(~(stale | failed | (sig > cfg.max_pos_sigma_m)))

    def _merge_duplicates(self) -> None:
        """Drop tracks that estimate the same object as a more senior track.

        Two tracks are duplicates when the squared Mahalanobis distance between their full
        states [x, y, vx, vy] under P_i + P_j is <= chi2(4).ppf(merge_gate_prob). This happens
        when a detection fails its track's gate and starts a new track next to it, after which
        radar and camera can keep feeding one copy each. Velocity is part of the test so that
        two objects passing through the same point (crossing, overtaking) are not merged; a
        newborn track's broad velocity prior leaves it close to any track at its position.
        Pairs are screened on position (its d2 is a lower bound) and resolved closest first. The
        senior track is the confirmed one, then the older one (lower uid). The other is
        deleted without fusing its state. (Taking the fresher copy's state into the senior
        identity was tried: on gyrovia seed 1 it cut fragmentations 235 -> 223 but raised ID
        switches 7 -> 15.)
        """
        tr = self.tracks
        n = len(tr)
        if n < 2:
            return
        gate = self.cfg.merge_gate
        d = tr.x[:, None, :2] - tr.x[None, :, :2]
        s_inv, _ = _inv2(tr.p[:, None, :2, :2] + tr.p[None, :, :2, :2])
        d2_pos = np.einsum("abi,abij,abj->ab", d, s_inv, d)
        ii, jj = np.nonzero(np.triu(d2_pos <= gate, k=1))
        if not len(ii):
            return
        dx = tr.x[ii] - tr.x[jj]
        d2 = np.einsum("ki,ki->k", dx, np.linalg.solve(tr.p[ii] + tr.p[jj], dx[..., None])[..., 0])
        keep_pair = d2 <= gate
        ii, jj, d2 = ii[keep_pair], jj[keep_pair], d2[keep_pair]
        alive = np.ones(n, dtype=bool)
        for k in np.argsort(d2, kind="stable"):
            i, j = ii[k], jj[k]
            if not (alive[i] and alive[j]):
                continue
            senior_i = (tr.confirmed[i], -tr.uid[i]) >= (tr.confirmed[j], -tr.uid[j])
            loser, keeper = (j, i) if senior_i else (i, j)
            alive[loser] = False
            self.merges += 1
            a, b = _majority(tr.sources[loser]), _majority(tr.sources[keeper])
            if a is not None and b is not None and a != b:
                self.merges_distinct_actors += 1
        tr.keep(alive)

    def _new_local_id(self) -> int:
        live = set(self.tracks.local_id[self.tracks.confirmed].tolist())
        if len(live) >= 1 << 16:
            raise RuntimeError("more than 65536 confirmed tracks alive at one station")
        while True:
            candidate = self.next_local
            self.next_local = (self.next_local + 1) % (1 << 16)
            if candidate not in live:
                return candidate

    # ----------------------------------------------------------------- outputs
    def confirmed_rows(self) -> dict[str, np.ndarray | list]:
        tr = self.tracks
        idx = np.flatnonzero(tr.confirmed)
        p = tr.p[idx]
        sx, sy = np.sqrt(p[:, 0, 0]), np.sqrt(p[:, 1, 1])
        rho = np.clip(p[:, 0, 1] / (sx * sy), -1.0, 1.0)
        votes = tr.votes[idx]
        cls = np.argmax(votes, axis=1)
        conf = votes[np.arange(len(idx)), cls] / votes.sum(axis=1)
        has_v = tr.n_updates[idx] >= self.cfg.velocity_min_updates
        return {
            "uid": tr.uid[idx],
            "local_object_id": tr.local_id[idx],
            "x": tr.x[idx, 0], "y": tr.x[idx, 1],
            "vx": tr.x[idx, 2], "vy": tr.x[idx, 3], "has_v": has_v,
            "sigma_x": sx, "sigma_y": sy, "rho_xy": rho,
            "sigma_vx": np.sqrt(p[:, 2, 2]), "sigma_vy": np.sqrt(p[:, 3, 3]),
            "cls": cls, "cls_conf": conf,
            "age_ms": self.t - tr.t_confirmed[idx],
            "source": [_majority(tr.sources[k]) for k in idx],
        }  # fmt: skip


def _majority(window: deque):
    """Most frequent source in the window, ties to the most recent; None means clutter."""
    counts = Counter(window)
    best = max(counts.values())
    for source in reversed(window):
        if counts[source] == best:
            return source
    return None


# --------------------------------------------------------------------- run level


def _station_detections(table: pa.Table) -> dict[int, dict[int, dict[str, _Detections]]]:
    """station -> t_ms -> sensor_id -> detections (input order preserved)."""
    names = ("station_id", "t_ms", "x", "y", "sigma_x", "sigma_y", "rho_xy", "cls_reported")
    cols = {n: table[n].to_numpy(zero_copy_only=False) for n in names}
    sensor = table["sensor_id"].to_pylist()
    source = table["source_actor_id"].to_pylist()
    groups: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for i in range(table.num_rows):
        groups[int(cols["station_id"][i])][int(cols["t_ms"][i])][sensor[i]].append(i)
    out: dict = {}
    for sid, by_t in groups.items():
        out[sid] = {}
        for t, by_sensor in by_t.items():
            out[sid][t] = {}
            for name, rows in by_sensor.items():
                idx = np.asarray(rows)
                sx, sy, rho = cols["sigma_x"][idx], cols["sigma_y"][idx], cols["rho_xy"][idx]
                r = np.empty((len(idx), 2, 2))
                r[:, 0, 0], r[:, 1, 1] = sx**2, sy**2
                r[:, 0, 1] = r[:, 1, 0] = rho * sx * sy
                out[sid][t][name] = _Detections(
                    z=np.column_stack([cols["x"][idx], cols["y"][idx]]),
                    r=r,
                    cls=cols["cls_reported"][idx].astype(np.int64),
                    source=[source[i] for i in rows],
                )
    return out


def track(
    detections: pa.Table,
    sensors: pa.Table,
    cfg: TrackerConfig,
    rng: np.random.Generator | None = None,
    station_times: dict[int, np.ndarray] | None = None,
) -> tuple[dict[str, pa.Table], dict]:
    """Track every station that has sensors. Returns ({observer_tracks, ego_tracks}, summary).

    station_times[station] lists the t_ms at which the station exists (for example, from
    ego_pose). Steps without any detection then count as misses. Without it, a station is
    stepped on the 100 ms grid between its first and last detection.
    `rng` is not consumed: the tracker is deterministic.
    """
    del rng  # interface symmetry only; see module docstring
    run_ids = set(detections["run_id"].unique().to_pylist()) | set(
        sensors["run_id"].unique().to_pylist()
    )
    if len(run_ids) > 1:
        raise ValueError("detections and sensors must belong to one run")
    run_id = next(iter(run_ids), "")
    order: dict[int, list[str]] = defaultdict(list)  # sensors in table order per station
    for sid, sensor_id in zip(sensors["station_id"].to_pylist(), sensors["sensor_id"].to_pylist(),
                              strict=True):  # fmt: skip
        order[int(sid)].append(sensor_id)
    grouped = _station_detections(detections)

    rows: dict[str, list] = defaultdict(list)
    uids: list[tuple[int, int]] = []
    nis: list[float] = []
    merges = [0, 0]
    for sid in sorted(order):
        by_t = grouped.get(sid, {})
        if station_times is not None and sid in station_times:
            times = np.asarray(station_times[sid], dtype=np.int64)
        elif by_t:
            times = np.arange(min(by_t), max(by_t) + STEP_MS, STEP_MS)
        else:
            continue
        unknown = set(by_t) - set(times.tolist())
        if unknown:
            raise ValueError(f"station {sid}: detections at t_ms outside its station_times")
        st = StationTracker(cfg)
        for t in times.tolist():
            st.predict(t)
            for sensor_id in order[sid]:
                det = by_t.get(t, {}).get(sensor_id)
                if det is not None:
                    st.update_sensor(det, t)
            st.end_step(t)
            out = st.confirmed_rows()
            n = len(out["uid"])
            if not n:
                continue
            rows["run_id"].extend([run_id] * n)
            rows["t_ms"].extend([t] * n)
            rows["station_id"].extend([sid] * n)
            for name in ("local_object_id", "x", "y", "sigma_x", "sigma_y", "rho_xy", "cls",
                         "cls_conf", "age_ms"):  # fmt: skip
                rows[name].extend(out[name].tolist())
            for name, sig in (("vx", "sigma_vx"), ("vy", "sigma_vy")):
                rows[name].extend(np.where(out["has_v"], out[name], np.nan).tolist())
                rows[sig].extend(np.where(out["has_v"], out[sig], np.nan).tolist())
            rows["source_actor_id"].extend(out["source"])
            uids.extend((sid, int(u)) for u in out["uid"])
        nis.extend(st.nis)
        merges[0] += st.merges
        merges[1] += st.merges_distinct_actors

    tables = _tables(rows)
    summary = diagnostics(tables["observer_tracks"], uids, nis, cfg)
    summary["merges"], summary["merges_distinct_actors"] = merges
    return tables, summary


def _tables(rows: dict[str, list]) -> dict[str, pa.Table]:
    schema = SCHEMAS["observer_tracks"]
    arrays = {}
    for f in schema:
        values = rows.get(f.name, [])
        if f.name in ("vx", "vy", "sigma_vx", "sigma_vy"):
            values = [None if v != v else v for v in values]  # NaN -> null
        arrays[f.name] = pa.array(values, type=f.type)
    observer = pa.table(arrays, schema=schema)
    ego_schema = SCHEMAS["ego_tracks"]
    ego = pa.table(
        {f.name: observer["station_id" if f.name == "receiver_id" else f.name] for f in ego_schema},
        schema=ego_schema,
    )
    tables = {"observer_tracks": observer, "ego_tracks": ego}
    for name, table in tables.items():
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    return tables


def diagnostics(observer: pa.Table, uids: list[tuple[int, int]], nis: list[float], cfg) -> dict:
    """Run summary: NIS consistency, ID switches, fragmentation and false tracks."""
    sources = observer["source_actor_id"].to_pylist()
    per_track: dict[tuple[int, int], list] = defaultdict(list)
    for key, src in zip(uids, sources, strict=True):
        per_track[key].append(src)
    id_switches = 0
    false_tracks = 0
    actor_tracks: dict[tuple[int, str], set] = defaultdict(set)
    for key, seq in per_track.items():
        known = [s for s in seq if s is not None]
        id_switches += sum(1 for a, b in zip(known[:-1], known[1:], strict=True) if a != b)
        if 2 * (len(seq) - len(known)) > len(seq):
            false_tracks += 1
        for s in set(known):
            actor_tracks[(key[0], s)].add(key)
    fragments = sum(len(v) - 1 for v in actor_tracks.values())
    nis_arr = np.asarray(nis, dtype=float)
    gate = cfg.gate
    summary = {
        "confirmed_tracks": len(per_track),
        "track_rows": observer.num_rows,
        "id_switches": id_switches,
        "fragmentations": fragments,
        "observer_actor_pairs": len(actor_tracks),
        "false_tracks": false_tracks,
        "nis": {"n": int(len(nis_arr)), "gate": gate},
    }
    if len(nis_arr) >= 2:
        ks = stats.kstest(nis_arr, stats.chi2(df=2).cdf)
        p_gate = stats.chi2.cdf(gate, df=2)
        ks_t = stats.kstest(nis_arr, lambda v: np.minimum(stats.chi2.cdf(v, df=2) / p_gate, 1.0))
        summary["nis"].update(
            mean=float(nis_arr.mean()),
            expected_mean_truncated=float(_truncated_mean(gate)),
            ks_chi2_stat=float(ks.statistic), ks_chi2_p=float(ks.pvalue),
            ks_gated_chi2_stat=float(ks_t.statistic), ks_gated_chi2_p=float(ks_t.pvalue),
        )  # fmt: skip
    return summary


def _truncated_mean(gate: float) -> float:
    """Mean of chi2(2) conditioned on <= gate (chi2(2) is exponential with mean 2)."""
    return 2.0 - gate * np.exp(-gate / 2.0) / (1.0 - np.exp(-gate / 2.0))


# --------------------------------------------------------------------- pipeline


def run_id_for(cfg: ScenarioConfig, suite: SensorSuite, tcfg: TrackerConfig) -> str:
    digest = config_hash({"scenario": cfg, "suite": suite.config, "types": suite.types,
                          "tracker": tcfg})  # fmt: skip
    return f"{cfg.network}-{digest[:8]}-s{cfg.seed}"


def generate(
    cfg: ScenarioConfig, suite: SensorSuite, tcfg: TrackerConfig, out_dir: str | Path
) -> tuple[Path, dict]:
    """Truth, sensing and tracking for one run, published under <out_dir>/runs/<run_id>/.

    Returns (run_dir, summary) with the tracker diagnostics and stage timings.
    """
    from exfmd.sim import truth as truth_mod

    timings: dict[str, float] = {}
    run_id = run_id_for(cfg, suite, tcfg)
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
    track_tables, summary = track(
        tables["sensor_detections"], tables["sensors"], tcfg,
        station_times={k: np.array(sorted(v)) for k, v in times.items()},
    )  # fmt: skip
    tables.update(track_tables)
    timings["tracking"] = time.perf_counter() - t0
    run_dir = Path(out_dir) / "runs" / run_id
    t0 = time.perf_counter()
    contract_io.write_run(run_dir, tables, static_map)
    timings["write"] = time.perf_counter() - t0
    summary["timings_s"] = timings
    summary["run_id"] = run_id
    return run_dir, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/scenarios/<name>.yaml")
    parser.add_argument("--sensors", default=str(SENSOR_CONFIG_DIR / "suites.yaml"))
    parser.add_argument("--tracker", default=str(TRACKER_CONFIG))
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
    run_dir, summary = generate(cfg, suite, load_tracker_config(args.tracker), args.out)
    print(f"run_dir: {run_dir}")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
