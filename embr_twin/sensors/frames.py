"""Attitude helpers shared by the sensor consumers."""
from __future__ import annotations

import math


def roll_pitch(q) -> tuple[float, float]:
    w, x, y, z = q
    if not all(map(math.isfinite, (w, x, y, z))):
        return math.nan, math.nan
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    return roll, pitch
