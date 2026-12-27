"""Synthetic GNSS receiver. Sensor generation: the only place that turns true position into a fix.

The estimator receives `GnssFix` packets and never the true position. A fix carries the
receiver's own accuracy figure, as real receivers report. With `drift_s` = 0 the errors of two fixes are independent,
which is kinder than reality: standing still and averaging then finds the exact place. Under trees it does not (averages
of 10 to 30 fixes were still 3.5 to 8 m off: https://pmc.ncbi.nlm.nih.gov/articles/PMC10016660/). With `drift_s` > 0 most
of the error wanders slowly, with that correlation time, and only a tenth of its variance is new in every fix.
"""
from __future__ import annotations

import collections
import math
from dataclasses import dataclass

import numpy as np

DRIFT_SHARE = 0.9  # of the error variance; ASSUMED, log a receiver standing still under the trees to replace it


@dataclass(frozen=True)
class GnssFix:
    t: float
    x: float
    y: float
    sigma_m: float


class GnssReceiver:
    def __init__(self, sigma_m: float, rate_hz: float = 1.0, rng: np.random.Generator | None = None,
                 drift_s: float = 0.0, late_s: float = 0.0) -> None:
        self.sigma, self.period = sigma_m, 1.0 / rate_hz
        self.rng = rng or np.random.default_rng(0)
        self.outage = False
        self.drift_s = drift_s
        self._drift = self.rng.normal(0, self.sigma, 2) * math.sqrt(DRIFT_SHARE) if drift_s > 0 else np.zeros(2)
        self._next = self.period
        self.late_s, self._coming = late_s, collections.deque()  # fixes measured but not delivered yet

    def start(self, t: float) -> None:
        self._next = t + self.period

    def sample(self, t: float, true_xy: tuple[float, float]) -> GnssFix | None:
        """The fix that arrives now, if any. A late one still says when it was measured."""
        fix = self._measure(t, true_xy)
        if self.late_s <= 0:
            return fix
        if fix is not None:
            self._coming.append(fix)
        return self._coming.popleft() if self._coming and self._coming[0].t + self.late_s <= t + 1e-9 else None

    def _measure(self, t: float, true_xy: tuple[float, float]) -> GnssFix | None:
        if t + 1e-9 < self._next:
            return None
        self._next += self.period
        n = self.rng.normal(0, self.sigma, 2)  # drawn even in an outage, so later fixes stay paired
        if self.drift_s > 0:
            keep = math.exp(-self.period / self.drift_s)
            self._drift = keep * self._drift + math.sqrt((1 - keep ** 2) * DRIFT_SHARE) * self.rng.normal(0, self.sigma, 2)
            n = self._drift + math.sqrt(1 - DRIFT_SHARE) * n
        return None if self.outage else GnssFix(t, true_xy[0] + n[0], true_xy[1] + n[1], self.sigma)
