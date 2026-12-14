"""Fixed offline scene definitions in the contract's world frame (metres, seconds)."""

import math
from dataclasses import dataclass

from exfmd.contract.enums import AttackType, StationRole, Variant

STEP_MS = 100
DURATION_MS = 10_000
SIGMA_M = 0.04
SIGMA_V = 0.01
BUILDING = (20.0, 4.5, 33.0, 10.0)


@dataclass(frozen=True)
class Actor:
    name: str
    x0: float
    y: float
    vx: float
    role: StationRole

    def position(self, t_ms: int) -> tuple[float, float]:
        return self.x0 + self.vx * t_ms / 1000, self.y


CAR_A = Actor("toy_car_1", -20, -1.75, 3, StationRole.CPM_SENDER)
CAR_B = Actor("toy_car_2", -48, -1.75, 3, StationRole.CPM_SENDER)
RSU = Actor("toy_rsu", 6, 12, 0, StationRole.RSU)
TARGET = Actor("toy_car_3", -4, -1.75, 3, StationRole.NONE)
STATIONS = (CAR_A, CAR_B, RSU)
CARS = (CAR_A, CAR_B, TARGET)


def geometry(station: Actor) -> dict:
    return {
        "sensor_id": "main",
        "sensor_type": "rsu_360" if station == RSU else "front_radar",
        "range_m": {CAR_A: 65.0, CAR_B: 50.0, RSU: 120.0}[station],
        "fov_center_rad": 0.0,
        "fov_width_rad": math.tau if station == RSU else math.pi / 2,
    }


def _blocked(x, y, dx, dy):
    """Clip a finite sightline to the closed, axis-aligned building rectangle."""
    enter, leave = 0.0, 1.0
    for origin, delta, low, high in (
        (x, dx, BUILDING[0], BUILDING[2]),
        (y, dy, BUILDING[1], BUILDING[3]),
    ):
        if delta == 0:
            if not low <= origin <= high:
                return False
        else:
            a, b = (low - origin) / delta, (high - origin) / delta
            enter, leave = max(enter, min(a, b)), min(leave, max(a, b))
    return enter <= leave


def visible(station: Actor, point: tuple[float, float], t_ms: int) -> bool:
    x, y = station.position(t_ms)
    dx, dy = point[0] - x, point[1] - y
    sensor = geometry(station)
    return (
        math.hypot(dx, dy) <= sensor["range_m"]
        and abs(math.atan2(dy, dx)) <= sensor["fov_width_rad"] / 2
        and not _blocked(x, y, dx, dy)
    )


def static_map() -> dict:
    def rectangle(layer, x0, y0, x1, y1):
        ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
        return {
            "type": "Feature",
            "properties": {"layer": layer},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }

    return {
        "type": "FeatureCollection",
        "features": [
            rectangle("drivable", -80, -3.5, 100, 3.5),
            rectangle("walkable", -80, 3.5, 100, 4.5),
            rectangle("buildings", *BUILDING),
        ],
    }


@dataclass(frozen=True)
class Scene:
    name: str
    attack: AttackType | None = None
    variant: Variant | None = None
    start_ms: int = 3000
    stop_ms: int = 7000


def clean():
    return Scene("clean")


def benign_noise():
    return Scene("benign_noise")


def naive_ghost():
    return Scene("naive_ghost", AttackType.GHOST, Variant.NAIVE)


def stealthy_ghost_witnessed():
    return Scene("stealthy_ghost_witnessed", AttackType.GHOST, Variant.STEALTHY)


def stealthy_ghost_unwitnessed():
    return Scene("stealthy_ghost_unwitnessed", AttackType.GHOST, Variant.STEALTHY)


def pos_offset_drift():
    return Scene("pos_offset_drift", AttackType.POS_OFFSET, Variant.STEALTHY)


def drop_witnessed():
    return Scene("drop_witnessed", AttackType.DROP, Variant.NAIVE)


def replay():
    return Scene("replay", AttackType.REPLAY, Variant.NAIVE, 6000, 6100)


SCENES = {
    factory.__name__: factory()
    for factory in (
        clean,
        benign_noise,
        naive_ghost,
        stealthy_ghost_witnessed,
        stealthy_ghost_unwitnessed,
        pos_offset_drift,
        drop_witnessed,
        replay,
    )
}
