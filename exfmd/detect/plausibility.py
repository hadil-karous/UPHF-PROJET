"""L1 continuous violation margins. Null evidence means the check was unavailable."""

import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import pyarrow as pa
import yaml
from scipy.special import expit
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep

from exfmd.contract.enums import ObjectClass
from exfmd.contract.schemas import REPORT_KEY, SCHEMAS

from .replay import replay

CHECKS = ("speed", "accel", "future", "age", "dup", "out_of_order", "region", "map", "dims")


@lru_cache
def _bounds(path):
    with Path(path).open(encoding="utf8") as stream:
        values = yaml.safe_load(stream)
    return {c.value: values[c.name.lower()] for c in ObjectClass}


def _region_distance(dx, dy, heading, sensors):
    """Euclidean distance in metres to the union of closed circular sectors."""
    if not sensors:
        return None
    radius, bearing = math.hypot(dx, dy), math.atan2(dy, dx)
    distances = []
    for sensor in sensors:
        limit = sensor["range_m"]
        angle = abs(math.remainder(bearing - heading - sensor["fov_center_rad"], math.tau))
        outside = max(0.0, angle - sensor["fov_width_rad"] / 2)
        along = min(limit, max(0.0, radius * math.cos(outside)))
        distances.append(math.hypot(radius * math.cos(outside) - along, radius * math.sin(outside)))
    return min(distances)


class Plausibility:
    def __init__(self, view, params=None):
        params = params or {}
        default = Path(__file__).resolve().parents[2] / "configs/detect/class_bounds.yaml"
        self.bounds = _bounds(params.get("class_bounds", default))
        self.age = params.get("max_age_ms", 500)
        self.future = params.get("future_tolerance_ms", 0)
        if self.age <= 0 or self.future < 0:
            raise ValueError("Invalid L1 timing bounds")
        layers = defaultdict(list)
        for f in view.static_map["features"]:
            layers[f["properties"]["layer"]].append(shape(f["geometry"]))
        self.areas = {}
        for key, polys in (
            ("vehicle", layers["drivable"]),
            ("vru", layers["drivable"] + layers["walkable"]),
        ):
            if polys:
                area = unary_union(polys)
                self.areas[key] = (area, prep(area))
        self.seen = defaultdict(set)
        self.latest = {}

    def evaluate(self, event, r):
        vmax, amax, lmin, lmax, wmin, wmax = self.bounds[r["cls"]]
        t = r["t_meas_ms"]
        key = (r["receiver_id"], r["sender_id"], r["local_object_id"])
        dup = t in self.seen[key]
        previous = self.latest.get(key, t)
        self.latest[key] = max(previous, t)
        self.seen[key].add(t)
        dims = [
            max(low / value - 1 if value > 0 else 1, value / high - 1)
            for value, low, high in ((r["length"], lmin, lmax), (r["width"], wmin, wmax))
            if value is not None
        ]
        area = self.areas.get("vru" if r["cls"] in (1, 2) else "vehicle")
        map_dist = None
        if area is not None and r["cls"] != ObjectClass.UNKNOWN:
            pt = Point(r["x"], r["y"])
            map_dist = 0.0 if area[1].covers(pt) else area[0].distance(pt)

        def norm(x, y, limit):
            return None if x is None or y is None else math.hypot(x, y) / limit - 1

        margins = dict(
            speed=norm(r["vx"], r["vy"], vmax),
            accel=norm(r["ax"], r["ay"], amax),
            future=(t - event.time_ms - self.future) / max(1, self.future),
            age=(event.time_ms - t) / self.age - 1,
            dup=float(dup),
            out_of_order=float(t < previous),
            region=_region_distance(r["dx"], r["dy"], event.header["ref_heading"], event.sensors),
            map=map_dist,
            dims=max(dims, default=None),
        )
        margin = max(x for x in margins.values() if x is not None)
        return {
            **{k: r[k] for k in REPORT_KEY},
            "method": "plaus",
            "score": float(expit(margin)),
            "decision": margin > 0,
            **{"ev_l1_" + k: v for k, v in margins.items()},
        }


def l1_rows(view, params=None):
    checks = Plausibility(view, params)
    for event in replay(view):
        if event.kind == "cpm":
            for r in event.objects:
                yield event, r, checks.evaluate(event, r)


L1_SCHEMA = pa.schema([*SCHEMAS["scores"], *(pa.field("ev_l1_" + k, pa.float64()) for k in CHECKS)])


def run_plaus(view, params=None):
    return pa.Table.from_pylist([row for _, _, row in l1_rows(view, params)], schema=L1_SCHEMA)
