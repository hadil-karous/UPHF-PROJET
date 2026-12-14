"""2-D occlusion geometry shared by the sensor model, labels (M1-6) and Member 2.

All geometry is in world frame W (metres, radians, heading counterclockwise from east).
A *box* is an oriented rectangle given as the row (cx, cy, heading, length, width), with
length along the heading. This is exactly how truth_actors describes an actor.

Visible fraction (contract field `visible_frac`: the fraction of the target outline visible
from the sensor). N rays are cast from the sensor origin at evenly spaced angles across the
target's angular extent, at the midpoints of N equal sub-intervals. Each ray samples the
point where it first meets the target's rectangle. A ray is blocked if, before that point, it
enters any occluder box (other actors) or intersects any building polygon. The visible
fraction is the share of unblocked rays. A sensor origin inside the target box sees it fully.

Ray-box tests are vectorised with the slab method. Buildings use a shapely STRtree.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import numpy as np
import shapely
from shapely import STRtree
from shapely.geometry import Polygon, shape

DEFAULT_N_RAYS = 9
_EPS = 1e-9


def _as_boxes(boxes) -> np.ndarray:
    arr = np.asarray(boxes, dtype=float)
    if arr.size == 0:
        return np.zeros((0, 5))
    arr = np.atleast_2d(arr)
    if arr.shape[1] != 5:
        raise ValueError("boxes must have shape (n, 5): cx, cy, heading, length, width")
    return arr


def box_corners(boxes) -> np.ndarray:
    """Corners of oriented boxes, shape (n, 4, 2), counterclockwise."""
    b = _as_boxes(boxes)
    c, s = np.cos(b[:, 2]), np.sin(b[:, 2])
    hl, hw = b[:, 3] / 2.0, b[:, 4] / 2.0
    local = np.array([[1, 1], [-1, 1], [-1, -1], [1, -1]], dtype=float)  # (4, 2) in (l, w)
    lx = local[None, :, 0] * hl[:, None]
    ly = local[None, :, 1] * hw[:, None]
    x = b[:, None, 0] + lx * c[:, None] - ly * s[:, None]
    y = b[:, None, 1] + lx * s[:, None] + ly * c[:, None]
    return np.stack([x, y], axis=-1)


def box_polygon(box) -> Polygon:
    return Polygon(box_corners(box)[0])


def _slab_entry(ox, oy, dx, dy, hl, hw) -> tuple[np.ndarray, np.ndarray]:
    """Slab test in box-local coordinates. All inputs broadcast together."""

    def slab(o_loc, d_loc, half):
        tiny = np.abs(d_loc) < 1e-12
        safe = np.where(tiny, 1.0, d_loc)
        t1 = (-half - o_loc) / safe
        t2 = (half - o_loc) / safe
        lo, hi = np.minimum(t1, t2), np.maximum(t1, t2)
        inside = np.abs(o_loc) <= half  # parallel ray: inside the slab forever or never
        lo = np.where(tiny, np.where(inside, -np.inf, np.inf), lo)
        hi = np.where(tiny, np.where(inside, np.inf, -np.inf), hi)
        return lo, hi

    lo_x, hi_x = slab(ox, dx, hl)
    lo_y, hi_y = slab(oy, dy, hw)
    t_min = np.maximum(lo_x, lo_y)
    t_max = np.minimum(hi_x, hi_y)
    hit = (t_max >= t_min) & (t_max >= 0.0)
    return np.where(hit, np.maximum(t_min, 0.0), np.inf), hit


def _local(origin, directions, boxes):
    """Origin and directions in box frames; directions/boxes broadcast as given."""
    c, s = np.cos(boxes[..., 2]), np.sin(boxes[..., 2])
    rel_x, rel_y = origin[0] - boxes[..., 0], origin[1] - boxes[..., 1]
    ox, oy = rel_x * c + rel_y * s, -rel_x * s + rel_y * c
    dx = directions[..., 0] * c + directions[..., 1] * s
    dy = -directions[..., 0] * s + directions[..., 1] * c
    return ox, oy, dx, dy, boxes[..., 3] / 2.0, boxes[..., 4] / 2.0


def ray_box_entry(origin, directions, boxes) -> tuple[np.ndarray, np.ndarray]:
    """Slab test of every ray against every oriented box.

    origin: (2,), directions: (R, 2) unit vectors, boxes: (M, 5).
    Returns (t_entry, hit), each (R, M). t_entry is the distance along the ray at which it
    enters the box (0 if the origin is inside, inf on a miss).
    """
    o = np.asarray(origin, dtype=float)
    d = np.atleast_2d(np.asarray(directions, dtype=float))
    b = _as_boxes(boxes)
    if len(b) == 0 or len(d) == 0:
        return np.full((len(d), len(b)), np.inf), np.zeros((len(d), len(b)), dtype=bool)
    return _slab_entry(*_local(o, d[:, None, :], b[None, :, :]))


def ray_box_entry_paired(origin, directions, boxes) -> tuple[np.ndarray, np.ndarray]:
    """Slab test of ray i against box i only. directions: (R, 2), boxes: (R, 5)."""
    o = np.asarray(origin, dtype=float)
    return _slab_entry(*_local(o, np.asarray(directions, dtype=float), _as_boxes(boxes)))


class BuildingIndex:
    """STRtree over building polygons. Answers which segments a building blocks."""

    def __init__(self, polygons: Iterable[Polygon]):
        self.polygons = [p for p in polygons if not p.is_empty]
        self.tree = STRtree(self.polygons) if self.polygons else None

    @classmethod
    def from_static_map(cls, static_map: dict) -> BuildingIndex:
        return cls(
            shape(f["geometry"])
            for f in static_map.get("features", [])
            if f["properties"]["layer"] == "buildings"
        )

    def __len__(self) -> int:
        return len(self.polygons)

    def blocks(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """Boolean (n,): does segment start[i] -> end[i] intersect any building?"""
        n = len(starts)
        blocked = np.zeros(n, dtype=bool)
        if self.tree is None or n == 0:
            return blocked
        coords = np.stack([starts, ends], axis=1)  # (n, 2, 2)
        segments = shapely.linestrings(coords)
        seg_idx, _ = self.tree.query(segments, predicate="intersects")
        blocked[np.unique(seg_idx)] = True
        return blocked

    def contains(self, points: np.ndarray) -> np.ndarray:
        """Boolean (n,): is point i inside (or on) a building?"""
        pts = np.atleast_2d(np.asarray(points, dtype=float))
        inside = np.zeros(len(pts), dtype=bool)
        if self.tree is None or len(pts) == 0:
            return inside
        idx, _ = self.tree.query(shapely.points(pts), predicate="intersects")
        inside[np.unique(idx)] = True
        return inside


def _buildings(buildings) -> BuildingIndex | None:
    if buildings is None or isinstance(buildings, BuildingIndex):
        return buildings
    return BuildingIndex(buildings)


def target_rays(origin, targets, n_rays: int = DEFAULT_N_RAYS):
    """Ray directions spanning each target's angular extent.

    Returns (directions (K, N, 2), t_target (K, N), inside (K,)), where t_target is the
    distance at which ray (k, i) first meets target k, and inside marks targets that contain
    the origin.
    """
    o = np.asarray(origin, dtype=float)
    t = _as_boxes(targets)
    k = len(t)
    corners = box_corners(t)  # (K, 4, 2)
    base = np.arctan2(t[:, 1] - o[1], t[:, 0] - o[0])  # (K,)
    ang = np.arctan2(corners[..., 1] - o[1], corners[..., 0] - o[0]) - base[:, None]
    ang = np.remainder(ang + np.pi, 2 * np.pi) - np.pi  # relative to the centre direction
    lo, hi = ang.min(axis=1), ang.max(axis=1)
    frac = (np.arange(n_rays) + 0.5) / n_rays
    theta = base[:, None] + lo[:, None] + frac[None, :] * (hi - lo)[:, None]  # (K, N)
    directions = np.stack([np.cos(theta), np.sin(theta)], axis=-1)
    entry, hit = ray_box_entry_paired(o, directions.reshape(-1, 2), np.repeat(t, n_rays, axis=0))
    entry, hit = entry.reshape(k, n_rays), hit.reshape(k, n_rays)
    centre_dist = np.hypot(t[:, 0] - o[0], t[:, 1] - o[1])
    # A ray aimed inside the angular span always meets the box; guard grazing round-off.
    t_target = np.where(hit, entry, centre_dist[:, None])
    inside = hit[:, 0] & (entry[:, 0] == 0.0)
    return directions, t_target, inside


def visible_fractions(
    origin,
    targets,
    occluders,
    buildings: BuildingIndex | Sequence[Polygon] | None = None,
    n_rays: int = DEFAULT_N_RAYS,
    target_occluder_index: Sequence[int] | None = None,
) -> np.ndarray:
    """Visible fraction of each target box (K, 5) seen from `origin`.

    occluders: (M, 5) boxes that can block rays (other actors). Do not include the observer's
    own body. When the targets are themselves among the occluders, pass
    target_occluder_index[k] = row of target k in `occluders` (or -1) so a target never
    occludes itself.
    """
    o = np.asarray(origin, dtype=float)
    t = _as_boxes(targets)
    occ = _as_boxes(occluders)
    k = len(t)
    if k == 0:
        return np.zeros(0)
    directions, t_target, inside = target_rays(o, t, n_rays)
    flat_dirs = directions.reshape(-1, 2)
    flat_tt = t_target.reshape(-1)
    blocked = np.zeros(k * n_rays, dtype=bool)
    if len(occ):
        t_occ, hit = ray_box_entry(o, flat_dirs, occ)  # (K*N, M)
        in_front = hit & (t_occ < flat_tt[:, None] - _EPS)
        if target_occluder_index is not None:
            own = np.repeat(np.asarray(target_occluder_index, dtype=int), n_rays)
            rows = np.nonzero(own >= 0)[0]
            in_front[rows, own[rows]] = False
        blocked |= in_front.any(axis=1)
    index = _buildings(buildings)
    if index is not None and len(index):
        ends = o + flat_dirs * flat_tt[:, None]
        starts = np.broadcast_to(o, ends.shape)
        blocked |= index.blocks(starts, ends)
    frac = 1.0 - blocked.reshape(k, n_rays).mean(axis=1)
    return np.where(inside, 1.0, frac)


def visible_fraction(
    sensor_origin,
    target_box,
    occluder_boxes,
    buildings: BuildingIndex | Sequence[Polygon] | None = None,
    n_rays: int = DEFAULT_N_RAYS,
) -> float:
    """Visible fraction of one target box from `sensor_origin` (pure function).

    occluder_boxes must not contain the target itself or the observer's own body.
    """
    return float(
        visible_fractions(sensor_origin, [target_box], occluder_boxes, buildings, n_rays)[0]
    )
