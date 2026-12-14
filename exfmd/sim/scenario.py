"""Scenario configuration and SUMO demand generation (Member 1).

A ScenarioConfig is read from configs/scenarios/<name>.yaml with
exfmd.contract.config.load_config. Demand comes from SUMO's randomTrips.py, run once per actor
type (car, truck, bicycle, pedestrian) with seeds drawn from an explicit numpy Generator,
so the same config and seed give the same trips.

Definitions:
- density: motor-vehicle insertions per km of vehicle lane per hour. Vehicle lane length
  counts non-internal lanes that allow vClass passenger. The total motor-vehicle rate is
  density * lane_km per hour.
- truck_share: share of motor-vehicle insertions that are trucks (vClass truck).
- vru_share: share of all insertions that are vulnerable road users (bicycles and
  pedestrians). cyclist_share_of_vru splits them between bicycles and pedestrians.
- penetration, cam_only_share: shares of motor vehicles (cars and trucks) that are CPM
  senders or CAM-only stations. Bicycles and pedestrians are never equipped.
- attacker_share: share of CPM senders that are attackers.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from exfmd.contract.config import load_config

REPO_ROOT = Path(__file__).resolve().parents[2]
NETWORKS_DIR = REPO_ROOT / "networks"
STEP_MS = 100  # contract: 100 ms simulation step

# Vehicle and person types written to the additional file loaded by SUMO and duarouter.
VTYPES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<additional>
    <vType id="car" vClass="passenger" length="4.50" width="1.80" minGap="2.50"/>
    <vType id="truck" vClass="truck" length="12.00" width="2.50" minGap="3.00"/>
    <vType id="bike" vClass="bicycle" length="1.60" width="0.65" minGap="0.50"/>
    <vType id="ped" vClass="pedestrian" length="0.215" width="0.478"/>
</additional>
"""

# Actor kind -> (trip-id prefix, vType id, vClass used to select edges).
ACTOR_KINDS = {
    "car": ("car_", "car", "passenger"),
    "truck": ("truck_", "truck", "truck"),
    "bike": ("bike_", "bike", "bicycle"),
    "ped": ("ped_", "ped", "pedestrian"),
}


@dataclass(frozen=True)
class ScenarioConfig:
    network: str
    seed: int
    density: float
    duration_s: float = 120.0
    warmup_s: float = 30.0
    vru_share: float = 0.0
    cyclist_share_of_vru: float = 0.5
    truck_share: float = 0.0
    penetration: float = 0.5
    cam_only_share: float = 0.0
    attacker_share: float = 0.0
    rsu_positions: tuple[tuple[float, float], ...] = ()
    fringe_factor: float = 1.0

    def __post_init__(self) -> None:
        # Normalise YAML ints to floats so the config hash does not depend on "60" vs "60.0".
        for f in fields(self):
            value = getattr(self, f.name)
            if (
                f.type in ("float", float)
                and isinstance(value, int)
                and not isinstance(value, bool)
            ):
                object.__setattr__(self, f.name, float(value))
        object.__setattr__(
            self,
            "rsu_positions",
            tuple((float(x), float(y)) for x, y in self.rsu_positions),
        )
        if not isinstance(self.seed, int) or isinstance(self.seed, bool) or self.seed < 0:
            raise ValueError("seed must be a non-negative integer")
        if not (self.network and "/" not in self.network and "\\" not in self.network):
            raise ValueError("network must be a single directory name under networks/")
        for name in (
            "vru_share",
            "cyclist_share_of_vru",
            "truck_share",
            "penetration",
            "cam_only_share",
            "attacker_share",
        ):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]")
        if self.vru_share >= 1.0:
            raise ValueError("vru_share must be below 1")
        if self.penetration + self.cam_only_share > 1.0 + 1e-12:
            raise ValueError("penetration + cam_only_share must not exceed 1")
        if self.density <= 0 or self.fringe_factor <= 0:
            raise ValueError("density and fringe_factor must be positive")
        for name in ("duration_s", "warmup_s"):
            value = getattr(self, name)
            if value < 0 or round(value * 1000) % STEP_MS:
                raise ValueError(f"{name} must be a non-negative multiple of 0.1 s")
        if self.duration_s <= 0:
            raise ValueError("duration_s must be positive")

    @property
    def warmup_ms(self) -> int:
        return round(self.warmup_s * 1000)

    @property
    def duration_ms(self) -> int:
        return round(self.duration_s * 1000)

    @property
    def net_file(self) -> Path:
        return NETWORKS_DIR / self.network / f"{self.network}.net.xml"

    @property
    def static_map_file(self) -> Path:
        return NETWORKS_DIR / self.network / "static_map.geojson"


def load_scenario(path: str | Path) -> ScenarioConfig:
    return load_config(path, ScenarioConfig)


def vehicle_lane_km(net_file: Path) -> float:
    import sumolib

    net = sumolib.net.readNet(str(net_file))
    metres = sum(
        lane.getLength()
        for edge in net.getEdges()
        for lane in edge.getLanes()
        if lane.allows("passenger")
    )
    return metres / 1000.0


def insertion_rates(cfg: ScenarioConfig, lane_km: float) -> dict[str, float]:
    """Insertions per hour for each actor kind."""
    motor = cfg.density * lane_km
    vru = motor * cfg.vru_share / (1.0 - cfg.vru_share)
    return {
        "car": motor * (1.0 - cfg.truck_share),
        "truck": motor * cfg.truck_share,
        "bike": vru * cfg.cyclist_share_of_vru,
        "ped": vru * (1.0 - cfg.cyclist_share_of_vru),
    }


def _sumo_env() -> dict[str, str]:
    import sumo

    env = dict(os.environ)
    env["SUMO_HOME"] = sumo.SUMO_HOME  # randomTrips --validate locates duarouter through it
    return env


def build_demand(cfg: ScenarioConfig, workdir: Path, rng: np.random.Generator) -> list[Path]:
    """Write the vType file and one trip file per actor kind with a non-zero rate.

    Returns the files SUMO must load, vTypes first. Seeds for randomTrips are drawn from
    `rng` in a fixed order (car, truck, bike, ped) whether or not a kind is used.
    """
    import sumo

    workdir.mkdir(parents=True, exist_ok=True)
    vtypes = workdir / "vtypes.add.xml"
    vtypes.write_text(VTYPES_XML, encoding="utf-8")
    end_s = (cfg.warmup_ms + cfg.duration_ms) / 1000.0
    rates = insertion_rates(cfg, vehicle_lane_km(cfg.net_file))
    seeds = rng.integers(0, 2**31 - 1, size=len(ACTOR_KINDS))
    random_trips = Path(sumo.SUMO_HOME) / "tools" / "randomTrips.py"
    files = [vtypes]
    jobs = []  # the per-kind randomTrips runs are independent: run them concurrently
    for (kind, (prefix, vtype, vclass)), seed in zip(ACTOR_KINDS.items(), seeds, strict=True):
        rate = rates[kind]
        if rate <= 0:
            continue
        out = workdir / f"{kind}.trips.xml"
        kind_dir = workdir / f"_{kind}"  # private cwd for randomTrips' intermediate files
        kind_dir.mkdir(exist_ok=True)
        cmd = [
            sys.executable, str(random_trips),
            "--net-file", str(cfg.net_file),
            "--output-trip-file", str(out),
            "--additional-files", str(vtypes),
            "--seed", str(int(seed)),
            "--begin", "0",
            "--end", f"{end_s:g}",
            "--period", repr(3600.0 / rate),
            "--random-depart",
            "--fringe-factor", f"{cfg.fringe_factor:g}",
            "--prefix", prefix,
            "--validate",
        ]  # fmt: skip
        if kind == "ped":
            cmd += ["--persontrips", "--trip-attributes", f'type="{vtype}"']
        else:
            cmd += [
                "--lanes",  # weight origins/destinations by lane count (ramp vs mainline)
                "--vclass", vclass,
                "--trip-attributes", f'type="{vtype}" departLane="best" departSpeed="max"',
            ]  # fmt: skip
        log = kind_dir / "randomTrips.log"
        with log.open("wb") as stream:
            proc = subprocess.Popen(
                cmd, cwd=kind_dir, env=_sumo_env(), stdout=stream, stderr=subprocess.STDOUT
            )
        jobs.append((kind, out, log, proc))
    failures = []
    for kind, out, log, proc in jobs:
        if proc.wait() != 0 or not out.is_file():
            failures.append(f"randomTrips failed for {kind}:\n{log.read_text(errors='replace')}")
        files.append(out)
    if failures:
        raise RuntimeError("\n".join(failures))
    return files


def expected_counts(cfg: ScenarioConfig) -> dict[str, float]:
    """Expected number of insertions per kind over warmup + duration (for reporting)."""
    rates = insertion_rates(cfg, vehicle_lane_km(cfg.net_file))
    hours = (cfg.warmup_ms + cfg.duration_ms) / 3.6e6
    return {kind: rate * hours for kind, rate in rates.items() if not math.isclose(rate, 0.0)}
