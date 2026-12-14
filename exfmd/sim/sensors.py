"""Probabilistic multi-sensor perception with 2-D occlusion (Member 1, task M1-2).

Turns truth_actors into noisy, incomplete and cluttered detections per observing station.

    python -m exfmd.sim.sensors --config configs/scenarios/gyrovia_default.yaml \
        --sensors configs/sensors/suites.yaml --out datasets/dev/sensing/

Model, per 100 ms scan (aligned to the truth t_ms) and per sensor of each observing station:

1. Sensor pose: origin = station centre + mount offset rotated by the station heading. The
   mount is measured from the front bumper (`ref: front`) or the centre (`ref: centre`).
   The boresight is station heading + fov_center_rad.
2. Candidates: every actor except the observer itself and RSUs (static stations, not
   perceivable objects), whose centre lies within range_m of the origin and within the FoV
   (|wrap(bearing - boresight)| <= fov_width/2; a width >= 2*pi is omnidirectional).
3. Visibility: visible_frac from exfmd.sim.occlusion, with all other actors (not the
   observer, whose 2-D body would otherwise contain a front-mounted origin) and the
   static-map buildings as occluders.
4. Detection: Bernoulli with pd = pd_range(cls, r) * weather.pd_scale * visible_frac, and
   only if visible_frac >= min_visible_frac. pd_range is pd0 up to decay_start_frac * range,
   then falls linearly to pd_min at full range.
5. Measurement: true centre + noise drawn independently along the radial axis (sensor to
   target) and the tangential axis, with sigma(r) = (sigma0 + k * r) * weather.sigma_scale.
   Rotating the axes into W gives the stored sigma_x, sigma_y and rho_xy, which equal the
   distribution actually sampled.
6. Reported class: drawn from the true class's row of the confusion matrix.
7. Clutter: Poisson(clutter_rate * weather.clutter_scale) false detections per scan,
   uniform in the FoV sector area, class from clutter_class_probs, sigma from the class model
   at that range, visible_frac = 0 and source_actor_id = null.

Randomness: one numpy Generator for the run, consumed in a fixed order (t_ms ascending,
stations by station_id, sensors in suite order, candidates by actor_id). The sensing stream
is child 3 of SeedSequence(scenario seed). truth.py uses children 0-2.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

import exfmd.contract.io as contract_io  # isort: skip  (must precede libsumo on Windows)
import numpy as np
import pyarrow as pa

from exfmd.contract.config import config_hash, load_config
from exfmd.contract.enums import ObjectClass, SensorType, StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.validate import validate_table
from exfmd.sim.occlusion import DEFAULT_N_RAYS, BuildingIndex, visible_fractions
from exfmd.sim.scenario import REPO_ROOT, ScenarioConfig, load_scenario

SENSOR_CONFIG_DIR = REPO_ROOT / "configs" / "sensors"
SENSOR_STREAM = 3  # SeedSequence child index for sensing (truth.py uses 0, 1, 2)
CLASS_NAMES = {
    "pedestrian": ObjectClass.PEDESTRIAN,
    "cyclist": ObjectClass.CYCLIST,
    "car": ObjectClass.CAR,
    "truck_bus": ObjectClass.TRUCK_BUS,
}
_CLASS_ORDER = tuple(CLASS_NAMES.values())  # perceivable classes, fixed order
_CLASS_ARR = np.asarray(_CLASS_ORDER, dtype=np.uint8)
_TWO_PI = 2.0 * math.pi


# ------------------------------------------------------------------ configuration


@dataclass(frozen=True)
class Mount:
    ref: str = "centre"  # "front" (from the front bumper) or "centre"
    x: float = 0.0  # forward, metres
    y: float = 0.0  # left, metres


@dataclass(frozen=True)
class NoiseModel:
    sigma0: dict[str, float]
    k: dict[str, float]


@dataclass(frozen=True)
class WeatherFactor:
    pd_scale: float = 1.0
    sigma_scale: float = 1.0
    clutter_scale: float = 1.0


@dataclass(frozen=True)
class SensorTypeConfig:
    sensor_type: str
    range_m: float
    fov_center_rad: float
    fov_width_rad: float
    mount: Mount
    pd0: dict[str, float]
    pd_min: dict[str, float]
    min_visible_frac: float
    radial: NoiseModel
    tangential: NoiseModel
    clutter_rate: float
    clutter_class_probs: dict[str, float]
    confusion: dict[str, dict[str, float]]
    weather: dict[str, WeatherFactor]
    decay_start_frac: float = 0.6

    def __post_init__(self) -> None:
        if self.sensor_type not in tuple(SensorType):
            raise ValueError(f"unknown sensor_type {self.sensor_type}")
        if self.mount.ref not in ("front", "centre"):
            raise ValueError("mount.ref must be 'front' or 'centre'")
        if self.range_m <= 0 or not 0 < self.fov_width_rad <= _TWO_PI + 1e-9:
            raise ValueError("range_m must be positive and fov_width_rad in (0, 2*pi]")
        if not 0 <= self.decay_start_frac < 1 or not 0 <= self.min_visible_frac <= 1:
            raise ValueError("decay_start_frac in [0, 1) and min_visible_frac in [0, 1]")
        for name in ("pd0", "pd_min", "clutter_class_probs", "confusion"):
            if set(getattr(self, name)) != set(CLASS_NAMES):
                raise ValueError(f"{name} must define exactly {sorted(CLASS_NAMES)}")
        for model in (self.radial, self.tangential):
            if set(model.sigma0) != set(CLASS_NAMES) or set(model.k) != set(CLASS_NAMES):
                raise ValueError("noise models must define every class")
            if min(model.sigma0.values()) <= 0 or min(model.k.values()) < 0:
                raise ValueError("sigma0 must be positive and k non-negative")
        for c in CLASS_NAMES:
            if not 0 <= self.pd_min[c] <= self.pd0[c] <= 1:
                raise ValueError(f"need 0 <= pd_min <= pd0 <= 1 for {c}")
            row = self.confusion[c]
            if set(row) - set(CLASS_NAMES) or not math.isclose(sum(row.values()), 1.0):
                raise ValueError(f"confusion row {c} must be a distribution over classes")
        if not math.isclose(sum(self.clutter_class_probs.values()), 1.0):
            raise ValueError("clutter_class_probs must sum to 1")
        if self.clutter_rate < 0:
            raise ValueError("clutter_rate must be non-negative")


@dataclass(frozen=True)
class SuiteConfig:
    weather: str = "clear"
    n_rays: int = DEFAULT_N_RAYS
    cpm_sender: tuple[str, ...] = ("front_radar", "front_camera")
    cpm_sender_lidar: bool = False
    rsu: tuple[str, ...] = ("rsu_360",)
    cam_only: tuple[str, ...] = ()

    def sensors_for(self, role: str) -> tuple[str, ...]:
        if role == StationRole.CPM_SENDER:
            extra = ("lidar_360",) if self.cpm_sender_lidar else ()
            return self.cpm_sender + tuple(s for s in extra if s not in self.cpm_sender)
        if role == StationRole.RSU:
            return self.rsu
        if role == StationRole.CAM_ONLY:
            return self.cam_only
        return ()


@dataclass(frozen=True)
class SensorSuite:
    """Resolved suite: settings plus the sensor types it refers to."""

    config: SuiteConfig
    types: dict[str, SensorTypeConfig] = field(default_factory=dict)

    def __post_init__(self) -> None:
        used = {s for role in StationRole for s in self.config.sensors_for(role)}
        missing = used - set(self.types)
        if missing:
            raise ValueError(f"sensor types not loaded: {sorted(missing)}")
        for name in used:
            if self.config.weather not in self.types[name].weather:
                raise ValueError(f"{name}: no weather factor for {self.config.weather!r}")


def load_sensor_type(path: str | Path) -> SensorTypeConfig:
    return load_config(path, SensorTypeConfig)


def load_suite(path: str | Path, sensor_dir: str | Path | None = None) -> SensorSuite:
    """Load a suite YAML and every sensor type it uses from <sensor_dir>/<type>.yaml."""
    path = Path(path)
    cfg = load_config(path, SuiteConfig)
    folder = Path(sensor_dir) if sensor_dir is not None else path.parent
    names = sorted({s for role in StationRole for s in cfg.sensors_for(role)})
    return SensorSuite(cfg, {n: load_sensor_type(folder / f"{n}.yaml") for n in names})


# ------------------------------------------------------------------ per-class model


class SensorModel:
    """Vectorised lookup of one sensor type's parameters under one weather condition."""

    def __init__(self, cfg: SensorTypeConfig, weather: str):
        self.cfg = cfg
        w = cfg.weather[weather]
        self.weather = w
        n = max(int(c) for c in ObjectClass) + 1

        def table(values: dict[str, float]) -> np.ndarray:
            arr = np.full(n, np.nan)
            for name, value in values.items():
                arr[int(CLASS_NAMES[name])] = value
            return arr

        self.pd0, self.pd_min = table(cfg.pd0), table(cfg.pd_min)
        self.r_s0, self.r_k = table(cfg.radial.sigma0), table(cfg.radial.k)
        self.t_s0, self.t_k = table(cfg.tangential.sigma0), table(cfg.tangential.k)
        self.confusion_cdf = np.zeros((n, len(_CLASS_ORDER)))
        for name, row in cfg.confusion.items():
            probs = np.array([row.get(_name(c), 0.0) for c in _CLASS_ORDER])
            self.confusion_cdf[int(CLASS_NAMES[name])] = np.cumsum(probs)
        clutter = np.array([cfg.clutter_class_probs[_name(c)] for c in _CLASS_ORDER])
        self.clutter_cdf = np.cumsum(clutter)

    def pd(self, cls: np.ndarray, r: np.ndarray, visible: np.ndarray | float = 1.0):
        """Detection probability for classes `cls` at ranges `r` with visible fraction."""
        cfg = self.cfg
        start = cfg.decay_start_frac * cfg.range_m
        frac = np.clip((r - start) / (cfg.range_m - start), 0.0, 1.0)
        base = self.pd0[cls] + (self.pd_min[cls] - self.pd0[cls]) * frac
        return np.clip(base * self.weather.pd_scale * visible, 0.0, 1.0)

    def sigmas(self, cls: np.ndarray, r: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Radial and tangential standard deviations (m) for classes `cls` at ranges `r`."""
        scale = self.weather.sigma_scale
        return (self.r_s0[cls] + self.r_k[cls] * r) * scale, (
            self.t_s0[cls] + self.t_k[cls] * r
        ) * scale

    @property
    def clutter_mean(self) -> float:
        return self.cfg.clutter_rate * self.weather.clutter_scale


def _name(cls: ObjectClass) -> str:
    return next(n for n, c in CLASS_NAMES.items() if c == cls)


def _wrap(a):
    return np.remainder(np.asarray(a) + np.pi, _TWO_PI) - np.pi


def in_fov(
    origin, boresight: float, range_m: float, fov_width: float, points
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mask of points inside range and FoV, plus their ranges and bearings."""
    pts = np.atleast_2d(np.asarray(points, dtype=float))
    dx, dy = pts[:, 0] - origin[0], pts[:, 1] - origin[1]
    r = np.hypot(dx, dy)
    bearing = np.arctan2(dy, dx)
    mask = r <= range_m
    if fov_width < _TWO_PI - 1e-9:
        mask &= np.abs(_wrap(bearing - boresight)) <= fov_width / 2.0
    return mask, r, bearing


def sensor_pose(cfg: SensorTypeConfig, cx, cy, heading, length) -> tuple[np.ndarray, float]:
    """World origin and boresight of a sensor mounted on a station."""
    forward = cfg.mount.x + (0.5 * length if cfg.mount.ref == "front" else 0.0)
    c, s = math.cos(heading), math.sin(heading)
    origin = np.array([cx + forward * c - cfg.mount.y * s, cy + forward * s + cfg.mount.y * c])
    return origin, float(_wrap(heading + cfg.fov_center_rad))


def rotate_covariance(sigma_r, sigma_t, bearing):
    """Return sigma_x, sigma_y, rho_xy of diag(sigma_r^2, sigma_t^2) rotated by bearing."""
    c, s = np.cos(bearing), np.sin(bearing)
    vr, vt = sigma_r**2, sigma_t**2
    sxx = vr * c * c + vt * s * s
    syy = vr * s * s + vt * c * c
    sxy = (vr - vt) * c * s
    sx, sy = np.sqrt(sxx), np.sqrt(syy)
    rho = np.clip(sxy / (sx * sy), -1.0, 1.0)
    return sx, sy, rho


@dataclass
class ScanResult:
    """Detections of one sensor scan (arrays of equal length)."""

    x: np.ndarray
    y: np.ndarray
    cls_reported: np.ndarray
    sigma_x: np.ndarray
    sigma_y: np.ndarray
    rho_xy: np.ndarray
    visible_frac: np.ndarray
    source_index: np.ndarray  # index into the target arrays, -1 for clutter

    def __len__(self) -> int:
        return len(self.x)


def scan(
    model: SensorModel,
    origin: np.ndarray,
    boresight: float,
    targets: np.ndarray,
    target_cls: np.ndarray,
    occluders: np.ndarray,
    target_occluder_index: np.ndarray,
    buildings: BuildingIndex | None,
    rng: np.random.Generator,
    n_rays: int = DEFAULT_N_RAYS,
    timers: dict | None = None,
) -> ScanResult:
    """One scan of one sensor.

    targets: (K, 5) boxes of perceivable actors (observer excluded), target_cls: (K,) uint8.
    occluders: (M, 5) boxes that may block rays (observer excluded).
    target_occluder_index[k]: row of target k in occluders (or -1).
    """
    cfg = model.cfg
    mask, r, bearing = in_fov(origin, boresight, cfg.range_m, cfg.fov_width_rad, targets[:, :2])
    idx = np.nonzero(mask)[0]
    t0 = time.perf_counter()
    vis = visible_fractions(
        origin, targets[idx], occluders, buildings, n_rays, target_occluder_index[idx]
    )
    if timers is not None:
        timers["occlusion"] += time.perf_counter() - t0
    cls = target_cls[idx].astype(int)
    pd = model.pd(cls, r[idx], vis)
    u = rng.random(len(idx))
    hit = (vis >= cfg.min_visible_frac) & (u < pd)
    det = idx[hit]
    cls_det = cls[hit]
    r_det, b_det = r[det], bearing[det]
    sig_r, sig_t = model.sigmas(cls_det, r_det)
    noise = rng.standard_normal((len(det), 2))
    nr, nt = noise[:, 0] * sig_r, noise[:, 1] * sig_t
    c, s = np.cos(b_det), np.sin(b_det)
    x = targets[det, 0] + nr * c - nt * s
    y = targets[det, 1] + nr * s + nt * c
    cdf = model.confusion_cdf[cls_det]
    reported = _CLASS_ARR[_cdf_pick(rng.random(len(det)), cdf)]
    sx, sy, rho = rotate_covariance(sig_r, sig_t, b_det)

    # Clutter: uniform over the FoV sector area.
    n_clutter = int(rng.poisson(model.clutter_mean))
    cr = cfg.range_m * np.sqrt(rng.random(n_clutter))
    width = min(cfg.fov_width_rad, _TWO_PI)
    cb = boresight + (rng.random(n_clutter) - 0.5) * width
    ccls = _CLASS_ARR[_cdf_pick(rng.random(n_clutter), model.clutter_cdf)]
    csr, cst = model.sigmas(ccls.astype(int), cr)
    csx, csy, crho = rotate_covariance(csr, cst, cb)
    return ScanResult(
        x=np.concatenate([x, origin[0] + cr * np.cos(cb)]),
        y=np.concatenate([y, origin[1] + cr * np.sin(cb)]),
        cls_reported=np.concatenate([reported, ccls]),
        sigma_x=np.concatenate([sx, csx]),
        sigma_y=np.concatenate([sy, csy]),
        rho_xy=np.concatenate([rho, crho]),
        visible_frac=np.concatenate([vis[hit], np.zeros(n_clutter)]),
        source_index=np.concatenate([det, np.full(n_clutter, -1)]),
    )


def _cdf_pick(u: np.ndarray, cdf: np.ndarray) -> np.ndarray:
    """Index of the category whose CDF interval contains u (cdf: (k,) or (n, k))."""
    picks = (u[:, None] >= np.atleast_2d(cdf)).sum(axis=1)
    return np.minimum(picks, len(_CLASS_ORDER) - 1)  # guards cdf[-1] round-off below 1


# ------------------------------------------------------------------ run-level tables


def _sensor_rows(name: str, run_id: str, key: str, stations: list[tuple[int, str]], suite):
    rows = []
    for station_id, role in stations:
        for sensor in suite.config.sensors_for(role):
            cfg = suite.types[sensor]
            rows.append(
                {
                    "run_id": run_id,
                    key: station_id,
                    "sensor_id": sensor,
                    "sensor_type": cfg.sensor_type,
                    "range_m": float(cfg.range_m),
                    "fov_center_rad": float(cfg.fov_center_rad),
                    "fov_width_rad": float(cfg.fov_width_rad),
                }
            )
    return pa.Table.from_pylist(rows, schema=SCHEMAS[name])


def sense(
    truth: pa.Table,
    static_map: dict,
    suite: SensorSuite,
    rng: np.random.Generator,
    timers: dict | None = None,
) -> dict[str, pa.Table]:
    """Return sensors, ego_sensors and sensor_detections for one run's truth_actors."""
    if timers is None:
        timers = defaultdict(float)
    run_ids = truth["run_id"].unique().to_pylist()
    if len(run_ids) != 1:
        raise ValueError("truth_actors must contain exactly one run")
    run_id = run_ids[0]
    buildings = BuildingIndex.from_static_map(static_map)
    models = {n: SensorModel(c, suite.config.weather) for n, c in suite.types.items()}

    t_ms = truth["t_ms"].to_numpy()
    order = np.lexsort((np.asarray(truth["actor_id"].to_pylist(), dtype=object), t_ms))
    t_ms = t_ms[order]
    actor = np.asarray(truth["actor_id"].to_pylist(), dtype=object)[order]
    cls = truth["cls"].to_numpy()[order]
    role = np.asarray(truth["role"].to_pylist(), dtype=object)[order]
    station = truth["station_id"].to_numpy(zero_copy_only=False)[order]
    boxes = np.stack(
        [truth[c].to_numpy()[order] for c in ("x", "y", "heading", "length", "width")], axis=1
    )

    stations = sorted(
        {
            (int(s), str(r))
            for s, r in zip(station, role, strict=True)
            if r in (StationRole.CPM_SENDER, StationRole.RSU, StationRole.CAM_ONLY)
            and suite.config.sensors_for(r)
        }
    )
    tables = {
        "sensors": _sensor_rows("sensors", run_id, "station_id", stations, suite),
        "ego_sensors": _sensor_rows("ego_sensors", run_id, "receiver_id", stations, suite),
    }

    cols = defaultdict(list)
    starts = np.flatnonzero(np.r_[True, t_ms[1:] != t_ms[:-1]])
    ends = np.r_[starts[1:], len(t_ms)]
    for a, b in zip(starts, ends, strict=True):
        step = slice(a, b)
        perceivable = np.isin(cls[step], [int(c) for c in _CLASS_ORDER]) & (
            role[step] != StationRole.RSU
        )
        obs_rows = [
            i for i in range(a, b) if not np.isnan(station[i]) and suite.config.sensors_for(role[i])
        ]
        obs_rows.sort(key=lambda i: int(station[i]))
        step_boxes = boxes[step]
        for i in obs_rows:
            local = i - a
            others = np.ones(b - a, dtype=bool)
            others[local] = False
            tgt_mask = perceivable & others
            tgt_rows = np.flatnonzero(tgt_mask)
            occ_rows = np.flatnonzero(others & (role[step] != StationRole.RSU))
            occ_index = np.full(b - a, -1)
            occ_index[occ_rows] = np.arange(len(occ_rows))
            occluders = step_boxes[occ_rows]
            sid = int(station[i])
            n_det = 0
            for sensor in suite.config.sensors_for(role[i]):
                model = models[sensor]
                origin, boresight = sensor_pose(model.cfg, *boxes[i, :4])
                # Occluders farther than range + max body size cannot block anything in range.
                near = np.hypot(*(occluders[:, :2] - origin).T) <= model.cfg.range_m + 15.0
                occ_sel = np.flatnonzero(near)
                remap = np.full(len(occluders), -1)
                remap[occ_sel] = np.arange(len(occ_sel))
                result = scan(
                    model,
                    origin,
                    boresight,
                    step_boxes[tgt_rows],
                    cls[step][tgt_rows],
                    occluders[occ_sel],
                    remap[occ_index[tgt_rows]],
                    buildings,
                    rng,
                    suite.config.n_rays,
                    timers,
                )
                src = actor[step][tgt_rows]
                for j in range(len(result)):
                    cols["run_id"].append(run_id)
                    cols["t_ms"].append(int(t_ms[a]))
                    cols["station_id"].append(sid)
                    cols["det_id"].append(f"{sensor}-{n_det + j}")
                    cols["sensor_id"].append(sensor)
                    k = int(result.source_index[j])
                    cols["source_actor_id"].append(str(src[k]) if k >= 0 else None)
                n_det += len(result)
                for name in ("x", "y", "cls_reported", "sigma_x", "sigma_y", "rho_xy"):
                    cols[name].extend(getattr(result, name).tolist())
                cols["visible_frac"].extend(result.visible_frac.tolist())
    schema = SCHEMAS["sensor_detections"]
    tables["sensor_detections"] = pa.table(
        {f.name: pa.array(cols[f.name], type=f.type) for f in schema}, schema=schema
    )
    for name, table in tables.items():
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    return tables


# ------------------------------------------------------------------ run pipeline


def sensing_rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed).spawn(SENSOR_STREAM + 1)[-1])


def run_id_for(cfg: ScenarioConfig, suite: SensorSuite) -> str:
    """{network}-{hash[:8]}-s{seed}; the hash covers the scenario and the sensor suite."""
    digest = config_hash({"scenario": cfg, "suite": suite.config, "types": suite.types})
    return f"{cfg.network}-{digest[:8]}-s{cfg.seed}"


def generate(cfg: ScenarioConfig, suite: SensorSuite, out_dir: str | Path) -> tuple[Path, dict]:
    """Simulate truth, sense, and publish <out_dir>/runs/<run_id>/. Returns (dir, timings)."""
    from exfmd.sim import truth as truth_mod

    timings: dict[str, float] = defaultdict(float)
    run_id = run_id_for(cfg, suite)
    static_map = json.loads(cfg.static_map_file.read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="exfmd-demand-") as work:
        tables = truth_mod.simulate(cfg, Path(work))
    timings["truth"] = time.perf_counter() - t0
    # truth.py stamps its own run_id; the sensing run ID also covers the sensor suite.
    for name in ("truth_actors", "ego_pose"):
        tables[name] = tables[name].set_column(
            0, "run_id", pa.array([run_id] * tables[name].num_rows, pa.string())
        )
    t0 = time.perf_counter()
    tables.update(sense(tables["truth_actors"], static_map, suite, sensing_rng(cfg.seed), timings))
    timings["sensing"] = time.perf_counter() - t0
    run_dir = Path(out_dir) / "runs" / run_id
    t0 = time.perf_counter()
    contract_io.write_run(run_dir, tables, static_map)
    timings["write"] = time.perf_counter() - t0
    return run_dir, dict(timings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/scenarios/<name>.yaml")
    parser.add_argument("--sensors", default=str(SENSOR_CONFIG_DIR / "suites.yaml"))
    parser.add_argument("--out", required=True, help="dataset version directory")
    parser.add_argument("--seed", type=int, default=None, help="override the scenario seed")
    parser.add_argument("--lidar", action="store_true", help="add lidar_360 to CPM senders")
    args = parser.parse_args(argv)
    cfg = load_scenario(args.config)
    if args.seed is not None:
        cfg = replace(cfg, seed=args.seed)
    suite = load_suite(args.sensors)
    if args.lidar:
        suite = load_suite_with(suite, cpm_sender_lidar=True, sensor_dir=Path(args.sensors).parent)
    start = time.perf_counter()
    run_dir, timings = generate(cfg, suite, args.out)
    total = time.perf_counter() - start
    import pyarrow.parquet as pq

    det = pq.read_table(run_dir / "sensor_detections.parquet")
    clutter = det["source_actor_id"].null_count
    print(f"run_dir: {run_dir}")
    print(f"sensor_detections: {det.num_rows} rows ({clutter} clutter)")
    print("timings: " + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(timings.items())))
    print(f"wall time: {total:.1f} s")
    return 0


def load_suite_with(suite: SensorSuite, sensor_dir: Path | None = None, **changes) -> SensorSuite:
    """Copy of `suite` with suite settings changed, loading any newly needed sensor types."""
    config = replace(suite.config, **changes)
    folder = sensor_dir if sensor_dir is not None else SENSOR_CONFIG_DIR
    names = {s for role in StationRole for s in config.sensors_for(role)}
    types = dict(suite.types)
    for name in sorted(names - set(types)):
        types[name] = load_sensor_type(folder / f"{name}.yaml")
    return SensorSuite(config, types)


if __name__ == "__main__":
    sys.exit(main())
