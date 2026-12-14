"""Deterministic SUMO truth recorder (Member 1, task M1-1).

Runs one scenario headless through libsumo (traci as a fallback) with a 100 ms step, then
writes truth_actors and ego_pose through exfmd.contract.io.write_run, together with the
network's static_map.geojson.

    python -m exfmd.sim.truth --config configs/scenarios/gyrovia_default.yaml \
        --out datasets/dev/truth_only/

The run is written to <out>/runs/<run_id>/ with run_id = {network}-{config_hash[:8]}-s{seed}.

Conventions (docs/contract.md):
- W is the SUMO net Cartesian frame. heading = sumo_angle_to_heading(angle), so 0 is east
  and pi/2 is north, counterclockwise.
- SUMO reports the front-bumper position. The centre is front - length/2 along the heading.
  The same rule is applied to pedestrians (SUMO person length 0.215 m), an assumption that
  shifts them by about 0.1 m at most.
- t_ms = simulation time - warmup, so recorded steps are t_ms = 0, 100, ..., duration - 100.
- vx, vy = speed along the heading. ax, ay are the finite difference of (vx, vy) over the
  previous step. On an actor's first step there is no previous velocity, so a vehicle's
  longitudinal acceleration from SUMO is used along the heading, and a person gets 0.
- Roles are drawn once per actor, in sorted-ID order, when it first appears. Only cars and
  trucks can be equipped: cpm_sender with probability penetration, cam_only with
  probability cam_only_share, otherwise none. Attackers are drawn among CPM senders
  (attacker_share). station_id is a random unique uint32 per equipped station or RSU.
- RSUs are static stations with role rsu at rsu_positions: cls unknown, heading 0, speed 0,
  1 m x 1 m footprint. They appear in truth_actors (actor_id rsu_<i>) and ego_pose.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

# Contract I/O must be imported before libsumo on Windows (docs/contract.md: Arrow DLL clash).
import exfmd.contract.io as contract_io  # isort: skip
import numpy as np
import pyarrow as pa

from exfmd.contract.config import config_hash
from exfmd.contract.enums import ObjectClass, StationRole
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import sumo_angle_to_heading
from exfmd.contract.validate import validate_table
from exfmd.sim.scenario import STEP_MS, ScenarioConfig, build_demand, load_scenario

RSU_SIZE_M = 1.0
_VCLASS_TO_CLS = {
    "passenger": ObjectClass.CAR,
    "truck": ObjectClass.TRUCK_BUS,
    "bus": ObjectClass.TRUCK_BUS,
    "bicycle": ObjectClass.CYCLIST,
}
_EQUIPPABLE = (ObjectClass.CAR, ObjectClass.TRUCK_BUS)


def front_to_centre(fx: float, fy: float, heading: float, length: float) -> tuple[float, float]:
    """SUMO reports the front bumper. Return the centre: front - length/2 along the heading."""
    return fx - 0.5 * length * math.cos(heading), fy - 0.5 * length * math.sin(heading)


def run_id_for(cfg: ScenarioConfig) -> str:
    return f"{cfg.network}-{config_hash(cfg)[:8]}-s{cfg.seed}"


def _sumo_module():
    try:
        import libsumo

        return libsumo
    except ImportError:  # pragma: no cover - fallback only
        import traci

        return traci


@dataclass
class _Actor:
    cls: ObjectClass
    role: StationRole
    station_id: int | None
    is_attacker: bool
    last_step: int = -2
    last_v: tuple[float, float] = (0.0, 0.0)


@dataclass
class _Roles:
    cfg: ScenarioConfig
    role_rng: np.random.Generator
    station_rng: np.random.Generator
    used_ids: set[int] = field(default_factory=set)

    def station_id(self) -> int:
        while True:
            value = int(self.station_rng.integers(1, 2**32, dtype=np.int64))
            if value not in self.used_ids:
                self.used_ids.add(value)
                return value

    def assign(self, cls: ObjectClass) -> _Actor:
        if cls not in _EQUIPPABLE:
            return _Actor(cls, StationRole.NONE, None, False)
        u = float(self.role_rng.random())
        if u < self.cfg.penetration:
            attacker = bool(self.role_rng.random() < self.cfg.attacker_share)
            return _Actor(cls, StationRole.CPM_SENDER, self.station_id(), attacker)
        if u < self.cfg.penetration + self.cfg.cam_only_share:
            return _Actor(cls, StationRole.CAM_ONLY, self.station_id(), False)
        return _Actor(cls, StationRole.NONE, None, False)


class _Columns:
    def __init__(self, name: str):
        self.name = name
        self.schema = SCHEMAS[name]
        self.data: dict[str, list] = {f.name: [] for f in self.schema}

    def add(self, **row) -> None:
        for key, values in self.data.items():
            values.append(row[key])

    def table(self) -> pa.Table:
        return pa.table(
            {f.name: pa.array(self.data[f.name], type=f.type) for f in self.schema},
            schema=self.schema,
        )


def _sumo_cmd(cfg: ScenarioConfig, demand: list[Path]) -> list[str]:
    import sumo

    end_s = (cfg.warmup_ms + cfg.duration_ms) / 1000.0
    return [
        str(Path(sumo.SUMO_HOME) / "bin" / "sumo"),
        "--net-file", str(cfg.net_file),
        "--additional-files", str(demand[0]),
        "--route-files", ",".join(str(p) for p in demand[1:]),
        "--step-length", "0.1",
        "--seed", str(cfg.seed),
        "--begin", "0",
        "--end", f"{end_s:g}",
        "--no-step-log", "true",
        "--duration-log.disable", "true",
        "--xml-validation", "never",
        "--no-warnings", "true",
    ]  # fmt: skip


def simulate(cfg: ScenarioConfig, workdir: Path) -> dict[str, pa.Table]:
    """Run SUMO for warmup + duration and return the truth_actors and ego_pose tables."""
    seq = np.random.SeedSequence(cfg.seed)
    demand_ss, role_ss, station_ss = seq.spawn(3)
    demand = build_demand(cfg, workdir, np.random.default_rng(demand_ss))
    roles = _Roles(cfg, np.random.default_rng(role_ss), np.random.default_rng(station_ss))
    run_id = run_id_for(cfg)

    rsus = []
    for i, (x, y) in enumerate(cfg.rsu_positions):
        rsus.append((f"rsu_{i}", x, y, roles.station_id()))

    truth, pose = _Columns("truth_actors"), _Columns("ego_pose")
    actors: dict[str, _Actor] = {}
    dt = STEP_MS / 1000.0
    warm_steps = cfg.warmup_ms // STEP_MS
    last_step = warm_steps + cfg.duration_ms // STEP_MS - 1

    sumo = _sumo_module()
    sumo.start(_sumo_cmd(cfg, demand))
    try:
        vehicle, person = sumo.vehicle, sumo.person
        for step in range(1, last_step + 1):
            sumo.simulationStep()
            sim_ms = round(sumo.simulation.getTime() * 1000)
            if sim_ms != step * STEP_MS:
                raise RuntimeError(f"SUMO time {sim_ms} ms differs from step {step}")
            record = step >= warm_steps
            t_ms = step * STEP_MS - cfg.warmup_ms
            for domain, ids in ((vehicle, sorted(vehicle.getIDList())),
                                (person, sorted(person.getIDList()))):  # fmt: skip
                is_vehicle = domain is vehicle
                for actor_id in ids:
                    actor = actors.get(actor_id)
                    if actor is None:
                        if is_vehicle:
                            vclass = vehicle.getVehicleClass(actor_id)
                            cls = _VCLASS_TO_CLS.get(vclass, ObjectClass.UNKNOWN)
                        else:
                            cls = ObjectClass.PEDESTRIAN
                        actor = actors[actor_id] = roles.assign(cls)
                    fx, fy = domain.getPosition(actor_id)
                    heading = sumo_angle_to_heading(domain.getAngle(actor_id))
                    speed = domain.getSpeed(actor_id)
                    cos_h, sin_h = math.cos(heading), math.sin(heading)
                    vx, vy = speed * cos_h, speed * sin_h
                    if actor.last_step == step - 1:
                        ax = (vx - actor.last_v[0]) / dt
                        ay = (vy - actor.last_v[1]) / dt
                    elif is_vehicle:
                        a_long = vehicle.getAcceleration(actor_id)
                        ax, ay = a_long * cos_h, a_long * sin_h
                    else:
                        ax = ay = 0.0
                    actor.last_step, actor.last_v = step, (vx, vy)
                    if not record:
                        continue
                    length = domain.getLength(actor_id)
                    width = domain.getWidth(actor_id)
                    x, y = front_to_centre(fx, fy, heading, length)
                    truth.add(
                        run_id=run_id, t_ms=t_ms, actor_id=actor_id, cls=int(actor.cls),
                        x=x, y=y, heading=heading, speed=speed, vx=vx, vy=vy, ax=ax, ay=ay,
                        length=length, width=width, station_id=actor.station_id,
                        role=str(actor.role), is_attacker=actor.is_attacker,
                    )  # fmt: skip
                    if actor.station_id is not None:
                        pose.add(
                            run_id=run_id, t_ms=t_ms, receiver_id=actor.station_id,
                            x=x, y=y, heading=heading, speed=speed, length=length, width=width,
                        )  # fmt: skip
            if record:
                for rsu_id, x, y, station_id in rsus:
                    truth.add(
                        run_id=run_id, t_ms=t_ms, actor_id=rsu_id, cls=int(ObjectClass.UNKNOWN),
                        x=x, y=y, heading=0.0, speed=0.0, vx=0.0, vy=0.0, ax=0.0, ay=0.0,
                        length=RSU_SIZE_M, width=RSU_SIZE_M, station_id=station_id,
                        role=str(StationRole.RSU), is_attacker=False,
                    )  # fmt: skip
                    pose.add(
                        run_id=run_id, t_ms=t_ms, receiver_id=station_id, x=x, y=y,
                        heading=0.0, speed=0.0, length=RSU_SIZE_M, width=RSU_SIZE_M,
                    )  # fmt: skip
    finally:
        sumo.close()

    tables = {
        "truth_actors": truth.table().sort_by([("t_ms", "ascending"), ("actor_id", "ascending")]),
        "ego_pose": pose.table().sort_by([("t_ms", "ascending"), ("receiver_id", "ascending")]),
    }
    for name, table in tables.items():
        errors = validate_table(name, table)
        if errors:
            raise ValueError("\n".join(errors))
    return tables


def record_truth(cfg: ScenarioConfig, out_dir: str | Path) -> Path:
    """Simulate `cfg` and publish <out_dir>/runs/<run_id>/. Returns the run directory."""
    run_dir = Path(out_dir) / "runs" / run_id_for(cfg)
    static_map = json.loads(cfg.static_map_file.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="exfmd-demand-") as work:
        tables = simulate(cfg, Path(work))
    contract_io.write_run(run_dir, tables, static_map)
    return run_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/scenarios/<name>.yaml")
    parser.add_argument("--out", required=True, help="dataset version directory")
    parser.add_argument("--seed", type=int, default=None, help="override the config seed")
    args = parser.parse_args(argv)
    cfg = load_scenario(args.config)
    if args.seed is not None:
        from dataclasses import replace

        cfg = replace(cfg, seed=args.seed)
    start = time.perf_counter()
    run_dir = record_truth(cfg, args.out)
    elapsed = time.perf_counter() - start
    import pyarrow.parquet as pq

    truth = pq.read_table(run_dir / "truth_actors.parquet")
    pose = pq.read_table(run_dir / "ego_pose.parquet")
    n_actors = len(set(truth["actor_id"].to_pylist()))
    print(f"run_dir: {run_dir}")
    print(f"truth_actors: {truth.num_rows} rows, {n_actors} actors; ego_pose: {pose.num_rows} rows")
    print(f"wall time: {elapsed:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
