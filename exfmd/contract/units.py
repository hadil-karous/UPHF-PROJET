"""Conversions between SUMO navigation angles and world-frame headings."""

import math


def wrap_angle(angle_rad: float) -> float:
    """Return the equivalent heading in [-pi, pi)."""
    wrapped = math.remainder(angle_rad, math.tau)
    return -math.pi if wrapped == math.pi else wrapped


def sumo_angle_to_heading(angle_deg: float) -> float:
    """Convert clockwise degrees from north to counterclockwise radians from east."""
    return wrap_angle(math.radians(90.0 - angle_deg % 360.0))


def heading_to_sumo_angle(heading_rad: float) -> float:
    """Return the equivalent SUMO navigation angle in [0, 360) degrees."""
    angle = (90.0 - math.degrees(wrap_angle(heading_rad))) % 360.0
    return 0.0 if angle == 360.0 else angle
