"""Build the eight labelled ten-second fixtures without a simulator."""

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pyarrow as pa

from exfmd.contract.config import config_hash
from exfmd.contract.enums import AttackType, BenignSubtype, Label, ObjectClass
from exfmd.contract.io import write_run
from exfmd.contract.schemas import SCHEMAS
from exfmd.contract.units import quantise_position, quantise_velocity
from exfmd.contract.version import CONTRACT_VERSION

from .scenes import (
    BUILDING,
    CAR_A,
    CARS,
    DURATION_MS,
    RSU,
    SCENES,
    SIGMA_M,
    SIGMA_V,
    STATIONS,
    STEP_MS,
    TARGET,
    Actor,
    Scene,
    geometry,
    static_map,
    visible,
)

DEFAULT_SEED = 41


@dataclass(frozen=True)
class Measurement:
    local_id: int
    actor: Actor | None
    t: int
    x: float
    y: float
    vx: float
    vy: float
    cls: ObjectClass = ObjectClass.CAR
    subtype: BenignSubtype | None = None
    born: int = 0

    def estimate(self):
        return dict(
            vx=self.vx,
            vy=self.vy,
            sigma_x=SIGMA_M,
            sigma_y=SIGMA_M,
            rho_xy=0.0,
            sigma_vx=SIGMA_V,
            sigma_vy=SIGMA_V,
            cls=self.cls,
            cls_conf=1.0,
            age_ms=self.t - self.born,
        )


def _config(scene: Scene, seed: int) -> dict:
    return dict(
        scene=scene,
        seed=seed,
        contract=CONTRACT_VERSION,
        fixture_version=1,
        duration_ms=DURATION_MS,
        step_ms=STEP_MS,
        sigma_m=SIGMA_M,
        sigma_v=SIGMA_V,
        actors=(*STATIONS, TARGET),
        sensors=[geometry(s) for s in STATIONS],
        building=BUILDING,
    )


def run_id_for(name: str, seed: int = DEFAULT_SEED) -> str:
    return f"toy-{config_hash(_config(SCENES[name], seed))[:8]}-s{seed}"


class _Builder:
    def __init__(self, scene: Scene, seed: int, rng: np.random.Generator):
        self.scene = scene
        self.run_id = run_id_for(scene.name, seed)
        self.rows = defaultdict(list)
        self.ids = {}
        for station in STATIONS:
            sid = int(rng.integers(1, 2**32))
            while sid in self.ids.values():
                sid = int(rng.integers(1, 2**32))
            self.ids[station] = sid
        # One Gaussian bias per sensor/target pair, persistent over this short track.
        self.bias = {
            (s, a): rng.normal(0, [SIGMA_M, SIGMA_M, SIGMA_V, SIGMA_V])
            for s in STATIONS
            for a in CARS
            if s != a
        }
        self.saved_reports = []
        self.add(
            "runs",
            network="toy",
            seed=seed,
            config_hash=config_hash(_config(scene, seed)),
            density=3 / (2 * 0.18),
            vru_share=0.0,
            penetration=2 / 3,
            perception_level="nominal",
            attacker_share=0.5 if scene.attack else 0.0,
            split="fixture",
        )
        for station, sid in self.ids.items():
            self.add("sensors", station_id=sid, **geometry(station))
            self.add("ego_sensors", receiver_id=sid, **geometry(station))

    def add(self, table, **values):
        self.rows[table].append(dict(run_id=self.run_id, **values))

    def poses_and_cams(self, t):
        for actor in (*STATIONS, TARGET):
            x, y = actor.position(t)
            sid = self.ids.get(actor)
            pose = dict(
                x=x,
                y=y,
                heading=0.0,
                speed=actor.vx,
                length=1.0 if actor == RSU else 4.5,
                width=1.0 if actor == RSU else 1.8,
            )
            cls = ObjectClass.UNKNOWN if actor == RSU else ObjectClass.CAR
            self.add(
                "truth_actors",
                t_ms=t,
                actor_id=actor.name,
                station_id=sid,
                role=actor.role,
                cls=cls,
                vx=actor.vx,
                vy=0.0,
                ax=0.0,
                ay=0.0,
                is_attacker=bool(self.scene.attack and actor == CAR_A),
                **pose,
            )
            if sid is None:
                continue
            self.add("ego_pose", t_ms=t, receiver_id=sid, **pose)
            if actor != RSU:
                cam = dict(station_id=sid, t_gen_ms=t, cls=cls, sigma_pos=0.01, **pose)
                self.add("cams_tx", **cam)
                for receiver in self.ids.values():
                    if receiver != sid:
                        self.add("rx_cams", receiver_id=receiver, sender_id=sid, t_rx_ms=t, **cam)

    def observations(self, station, t):
        reports = []
        for local, actor in enumerate(CARS, 1):
            if actor == station or not visible(station, actor.position(t), t):
                continue
            x, y = actor.position(t)
            bx, by, bvx, bvy = self.bias[station, actor]
            m = Measurement(local, actor, t, x + bx, y + by, actor.vx + bvx, bvy)
            if self.scene.name == "benign_noise" and station == CAR_A and actor == TARGET:
                if t == 5000:
                    m = replace(m, cls=ObjectClass.CYCLIST, subtype=BenignSubtype.MISCLASS)
                if t == 6500:
                    m = replace(m, x=x + 4 * SIGMA_M, y=y, subtype=BenignSubtype.LOC_OUTLIER)
            reports.append(m)
        if self.scene.name == "benign_noise" and station == CAR_A and t == 2500:
            x, _ = station.position(t)
            reports.append(
                Measurement(501, None, t, x + 24, 1.75, 0, 0, subtype=BenignSubtype.CLUTTER, born=t)
            )
        sid = self.ids[station]
        for m in reports:
            source = m.actor.name if m.actor else None
            self.add(
                "sensor_detections",
                t_ms=t,
                station_id=sid,
                det_id=f"d{m.local_id}",
                sensor_id="main",
                x=m.x,
                y=m.y,
                cls_reported=m.cls,
                sigma_x=SIGMA_M,
                sigma_y=SIGMA_M,
                rho_xy=0.0,
                visible_frac=1.0,
                source_actor_id=source,
            )
            track = dict(t_ms=t, local_object_id=m.local_id, x=m.x, y=m.y, **m.estimate())
            self.add("observer_tracks", station_id=sid, source_actor_id=source, **track)
            self.add("ego_tracks", receiver_id=sid, **track)
        return reports

    def witnesses(self, sender, m):
        point = m.actor.position(m.t) if m.actor else (m.x, m.y)
        # Each source contributes once, also when it is the receiving station.
        sources = {
            s
            for s in STATIONS
            if s != sender
            and not (s == CAR_A and self.scene.attack)
            and ((s == m.actor and s in CARS) or visible(s, point, m.t))
        }
        return min(2, len(sources))

    def edit(self, msg_id, m, op, **parameters):
        self.add(
            "injection_log",
            edit_id=f"{msg_id}-{m.local_id}",
            episode_id="episode-1",
            attacker_station_id=self.ids[CAR_A],
            attack_type=self.scene.attack,
            variant=self.scene.variant,
            op=op,
            msg_id=msg_id,
            local_object_id=m.local_id,
            target_actor_id=m.actor.name if m.actor else None,
            params_json=json.dumps(parameters, sort_keys=True),
            t_start_ms=self.scene.start_ms,
            t_end_ms=self.scene.stop_ms,
        )

    def received_objects(self, sender, header, now, reports, edited):
        sid = self.ids[sender]
        msg_id = header["msg_id"]
        for m in reports:
            obj = dict(
                msg_id=msg_id,
                local_object_id=m.local_id,
                t_meas_ms=m.t,
                dx=quantise_position(m.x - header["ref_x"]),
                dy=quantise_position(m.y - header["ref_y"]),
                ax=None,
                ay=None,
                length=None,
                width=None,
                **m.estimate(),
            )
            obj.update(vx=quantise_velocity(m.vx), vy=quantise_velocity(m.vy))
            self.add("cpm_objects_tx", **obj)
            malicious = m.local_id in edited
            label = Label.BENIGN_ERROR if m.subtype else Label.GENUINE
            for receiver in self.ids.values():
                if receiver == sid:
                    continue
                self.add("rx_cpm_objects", receiver_id=receiver, sender_id=sid, t_rx_ms=now, **obj)
                self.add(
                    "labels",
                    receiver_id=receiver,
                    sender_id=sid,
                    msg_id=msg_id,
                    local_object_id=m.local_id,
                    label=Label.MALICIOUS if malicious else label,
                    subtype=m.subtype,
                    attack_type=self.scene.attack if malicious else None,
                    variant=self.scene.variant if malicious else None,
                    episode_id="episode-1" if malicious else None,
                    verifiability=self.witnesses(sender, m),
                    truth_actor_id=m.actor.name if m.actor else None,
                )

    def message(self, sender, t):
        sid = self.ids[sender]
        msg_id = f"{sid}-{t // STEP_MS}"
        reports = self.observations(sender, t)
        scene = self.scene
        edited = set()
        gen = t
        if sender == CAR_A and scene.attack == AttackType.REPLAY and t == 3000:
            self.saved_reports = reports.copy()
        if sender == CAR_A and scene.start_ms <= t < scene.stop_ms and scene.attack:
            if scene.attack == AttackType.GHOST:
                elapsed = (t - scene.start_ms) / 1000
                x, y = (36.0, -1.75) if scene.name == "stealthy_ghost_unwitnessed" else (9.0, 1.75)
                vx = 85.0 if scene.name == "naive_ghost" else 1.0
                ghost = Measurement(501, None, t, x + elapsed, y, vx, 0.0, born=scene.start_ms)
                reports.append(ghost)
                edited.add(ghost.local_id)
                self.edit(msg_id, ghost, "add")
            elif scene.attack == AttackType.REPLAY:
                gen, reports = 3000, self.saved_reports
                for m in reports:
                    edited.add(m.local_id)
                    self.edit(msg_id, m, "modify", original_generation_ms=gen)
            else:
                index = next(i for i, m in enumerate(reports) if m.actor == TARGET)
                m = reports[index]
                if scene.attack == AttackType.DROP:
                    reports.pop(index)
                    self.edit(msg_id, m, "drop")
                    for receiver in self.ids.values():
                        if receiver != sid:
                            x, y = TARGET.position(t)
                            self.add(
                                "drop_labels",
                                receiver_id=receiver,
                                msg_id=msg_id,
                                dropped_actor_id=TARGET.name,
                                attack_type=scene.attack,
                                variant=scene.variant,
                                episode_id="episode-1",
                                x=x,
                                y=y,
                                verifiability=self.witnesses(sender, m),
                            )
                elif scene.attack == AttackType.POS_OFFSET:
                    offset = 0.5 * (t - scene.start_ms + STEP_MS) / 1000
                    reports[index] = replace(m, x=m.x + offset)
                    edited.add(m.local_id)
                    self.edit(msg_id, m, "modify", offset_x_m=offset)
        x, y = sender.position(gen)
        header = dict(
            msg_id=msg_id,
            station_id=sid,
            t_gen_ms=gen,
            ref_x=quantise_position(x),
            ref_y=quantise_position(y),
            ref_heading=0.0,
            ref_sigma=0.01,
            n_objects=len(reports),
            sensor_info_json=(
                json.dumps([geometry(sender)], sort_keys=True) if gen % 1000 == 0 else None
            ),
        )
        self.add("cpm_messages_tx", **header)
        for receiver in self.ids.values():
            if receiver != sid:
                self.add(
                    "rx_cpm_messages", receiver_id=receiver, sender_id=sid, t_rx_ms=t, **header
                )
        self.received_objects(sender, header, t, reports, edited)


def build_scene(name: str, out: str | Path, seed: int = DEFAULT_SEED) -> Path:
    """Write one complete contract run beneath a dataset root and return its directory."""
    builder = _Builder(SCENES[name], seed, np.random.default_rng(seed))
    for t in range(0, DURATION_MS, STEP_MS):
        builder.poses_and_cams(t)
        for station in STATIONS:
            builder.message(station, t)
    tables = {
        name: pa.Table.from_pylist(builder.rows[name], schema=schema)
        for name, schema in SCHEMAS.items()
        if name != "static_map"
    }
    directory = Path(out) / "runs" / builder.run_id
    write_run(directory, tables, static_map())
    return directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", choices=[*SCENES, "all"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    for name in SCENES if args.scene == "all" else (args.scene,):
        print(name, build_scene(name, args.out, args.seed))


if __name__ == "__main__":
    main()
