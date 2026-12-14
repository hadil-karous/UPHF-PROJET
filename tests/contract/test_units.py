import math

import pytest

from exfmd.contract.units import heading_to_sumo_angle, sumo_angle_to_heading, wrap_angle


@pytest.mark.parametrize(
    ("angle_deg", "heading_rad"),
    [(0, math.pi / 2), (90, 0), (180, -math.pi / 2), (270, -math.pi)],
)
def test_sumo_cardinal_directions(angle_deg, heading_rad):
    assert sumo_angle_to_heading(angle_deg) == pytest.approx(heading_rad)
    assert heading_to_sumo_angle(heading_rad) == pytest.approx(angle_deg)


@pytest.mark.parametrize("angle", [-721.125, -43.5, 0, 359.9999, 360, 1234.5])
def test_angle_round_trip(angle):
    heading = sumo_angle_to_heading(angle)
    assert -math.pi <= heading < math.pi
    assert heading_to_sumo_angle(heading) == pytest.approx(angle % 360)


def test_wrap_at_signed_boundary():
    for turns in (-3, -1, 1, 3):
        assert wrap_angle(turns * math.pi) == -math.pi
    assert wrap_angle(math.nextafter(math.pi, 0)) == math.nextafter(math.pi, 0)
    assert wrap_angle(math.nextafter(math.pi, math.inf)) < 0
