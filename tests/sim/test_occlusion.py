"""M1-2: 2-D occlusion geometry (exfmd.sim.occlusion)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from shapely.geometry import box

from exfmd.sim.occlusion import (
    BuildingIndex,
    box_corners,
    ray_box_entry,
    visible_fraction,
    visible_fractions,
)

ORIGIN = (0.0, 0.0)
TRUCK = (20.0, 0.0, 0.0, 12.0, 2.5)  # cx, cy, heading, length, width
CAR = (4.5, 1.8)


def car(x: float, y: float, heading: float = 0.0):
    return (x, y, heading, *CAR)


def test_car_directly_behind_truck_is_invisible() -> None:
    assert visible_fraction(ORIGIN, car(33.0, 0.0), [TRUCK]) < 0.2


def test_car_beside_truck_is_visible() -> None:
    assert visible_fraction(ORIGIN, car(33.0, 6.0), [TRUCK]) == 1.0
    # Same lateral offset on the other side: still fully visible.
    assert visible_fraction(ORIGIN, car(33.0, -6.0), [TRUCK]) == 1.0


def test_building_between_sensor_and_target_blocks_it() -> None:
    wall = box(10.0, -5.0, 15.0, 5.0)
    assert visible_fraction(ORIGIN, car(33.0, 0.0), [], [wall]) == 0.0
    # Building off the line of sight does not block.
    assert visible_fraction(ORIGIN, car(33.0, 0.0), [], [box(10.0, 8.0, 15.0, 12.0)]) == 1.0
    # A building behind the target does not block either.
    assert visible_fraction(ORIGIN, car(33.0, 0.0), [], [box(40.0, -5.0, 45.0, 5.0)]) == 1.0


def test_unoccluded_target_is_fully_visible() -> None:
    assert visible_fraction(ORIGIN, car(33.0, 0.0), []) == 1.0


def test_partial_occlusion_gives_intermediate_fraction() -> None:
    # A thin pole covering the upper half of the target's angular extent.
    frac = visible_fraction(ORIGIN, (30.0, 0.0, 0.0, 4.5, 4.0), [(10.0, 1.0, 0.0, 1.0, 2.0)])
    assert 0.2 < frac < 0.8


def test_occluder_behind_target_does_not_block() -> None:
    assert visible_fraction(ORIGIN, car(15.0, 0.0), [TRUCK]) == 1.0


def test_wrap_at_pi_target_due_west() -> None:
    # Target and truck west of the sensor: angular extent straddles +/- pi.
    truck_w = (-20.0, 0.0, math.pi, 12.0, 2.5)
    assert visible_fraction(ORIGIN, car(-33.0, 0.0, math.pi), [truck_w]) < 0.2
    assert visible_fraction(ORIGIN, car(-33.0, 6.0, math.pi), [truck_w]) == 1.0
    assert visible_fraction(ORIGIN, car(-33.0, 0.0, math.pi), []) == 1.0


def test_rotated_target_and_occluder() -> None:
    # Same scene rotated by 37 degrees gives the same fractions.
    a = math.radians(37.0)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])

    def turn(b):
        x, y = rot @ np.array(b[:2])
        return (x, y, b[2] + a, b[3], b[4])

    assert visible_fraction(ORIGIN, turn(car(33.0, 0.0)), [turn(TRUCK)]) < 0.2
    assert visible_fraction(ORIGIN, turn(car(33.0, 6.0)), [turn(TRUCK)]) == 1.0


def test_origin_inside_target_sees_it() -> None:
    assert visible_fraction((20.0, 0.0), TRUCK, [car(25.0, 0.0)]) == 1.0


def test_batch_excludes_each_target_from_its_own_occluders() -> None:
    targets = np.array([TRUCK, car(33.0, 0.0), car(33.0, 6.0)])
    fracs = visible_fractions(ORIGIN, targets, targets, None, 9, [0, 1, 2])
    assert fracs[0] == 1.0 and fracs[1] < 0.2 and fracs[2] == 1.0
    single = [visible_fraction(ORIGIN, targets[k], np.delete(targets, k, axis=0)) for k in range(3)]
    np.testing.assert_allclose(fracs, single)


def test_ray_box_entry_distances() -> None:
    dirs = np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]])
    t, hit = ray_box_entry(ORIGIN, dirs, [TRUCK])
    assert hit[:, 0].tolist() == [True, False, False]
    assert t[0, 0] == pytest.approx(14.0)  # 20 - 12/2
    t, hit = ray_box_entry((20.0, 0.0), dirs, [TRUCK])  # origin inside the box
    assert hit[:, 0].all() and (t[:, 0] == 0.0).all()


def test_box_corners_orientation() -> None:
    corners = box_corners((0.0, 0.0, math.pi / 2, 4.0, 2.0))[0]
    # Length 4 along +y after a quarter turn: corners at y = +/- 2, x = +/- 1.
    assert sorted(map(tuple, np.round(corners, 9))) == [(-1, -2), (-1, 2), (1, -2), (1, 2)]


def test_building_index_from_static_map() -> None:
    static_map = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"layer": "buildings"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[10, -5], [15, -5], [15, 5], [10, 5], [10, -5]]],
                },
            },
            {
                "type": "Feature",
                "properties": {"layer": "drivable"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[-50, -2], [50, -2], [50, 2], [-50, 2], [-50, -2]]],
                },
            },
        ],
    }
    index = BuildingIndex.from_static_map(static_map)
    assert len(index) == 1  # drivable is not an occluder
    assert visible_fraction(ORIGIN, car(33.0, 0.0), [], index) == 0.0
    assert index.contains(np.array([[12.0, 0.0], [0.0, 0.0]])).tolist() == [True, False]
