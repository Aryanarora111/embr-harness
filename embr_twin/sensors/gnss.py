"""Synthetic GNSS receiver. Sensor generation: the only place that turns true position into a fix.

The estimator receives `GnssFix` packets and never the true position. A fix carries the
receiver's own accuracy figure, as real receivers report. Errors are white here; multipath and
canopy effects are NOT modelled.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class GnssFix:
    t: float
    x: float
    y: float
    sigma_m: float


class GnssReceiver:
    def __init__(self, sigma_m: float, rate_hz: float = 1.0, rng: np.random.Generator | None = None) -> None:
        self.sigma, self.period = sigma_m, 1.0 / rate_hz
        self.rng = rng or np.random.default_rng(0)
        self.outage = False
        self._next = self.period

    def start(self, t: float) -> None:
        self._next = t + self.period

    def sample(self, t: float, true_xy: tuple[float, float]) -> GnssFix | None:
        if t + 1e-9 < self._next:
            return None
        self._next += self.period
        n = self.rng.normal(0, self.sigma, 2)  # drawn even in an outage, so later fixes stay paired
        return None if self.outage else GnssFix(t, true_xy[0] + n[0], true_xy[1] + n[1], self.sigma)
