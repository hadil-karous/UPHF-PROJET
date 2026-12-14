"""Conversions between SUMO navigation angles and world-frame headings."""

import math
from decimal import ROUND_HALF_EVEN, Decimal

POSITION_STEP_M = 0.01
VELOCITY_STEP_M_S = 0.01
SIGMA_STEP = 0.01
HEADING_STEP_DEG = 0.1


def _quantise(value: float, step: float) -> float:
    if not math.isfinite(value):
        raise ValueError("Transmitted quantities must be finite")
    quantum = Decimal(str(step))
    ticks = (Decimal(str(value)) / quantum).to_integral_value(rounding=ROUND_HALF_EVEN)
    return float(ticks * quantum)


def quantise_position(value_m: float) -> float:
    return _quantise(value_m, POSITION_STEP_M)


def quantise_velocity(value_m_s: float) -> float:
    return _quantise(value_m_s, VELOCITY_STEP_M_S)


def quantise_sigma(value: float) -> float:
    if value <= 0:
        raise ValueError("Standard deviation must be positive")
    return max(_quantise(value, SIGMA_STEP), SIGMA_STEP)


def quantise_heading(heading_rad: float) -> float:
    degrees = _quantise(math.degrees(wrap_angle(heading_rad)), HEADING_STEP_DEG)
    return wrap_angle(math.radians(degrees))


def wrap_angle(angle_rad: float) -> float:
    """Return the equivalent heading in (-pi, pi]."""
    wrapped = math.remainder(angle_rad, math.tau)
    return math.pi if wrapped == -math.pi else wrapped


def sumo_angle_to_heading(angle_deg: float) -> float:
    """Convert clockwise degrees from north to counterclockwise radians from east."""
    return wrap_angle(math.radians(90.0 - angle_deg % 360.0))


def heading_to_sumo_angle(heading_rad: float) -> float:
    """Return the equivalent SUMO navigation angle in [0, 360) degrees."""
    angle = (90.0 - math.degrees(wrap_angle(heading_rad))) % 360.0
    return 0.0 if angle == 360.0 else angle
