"""What the thermal sensor has looked at inside the search area, and where to look next.

A cell counts as seen only when a thermal sample point fell within `SEEN_R` of it. Driving past is
not enough. The denominator is the whole operator-given area, fixed at the start, so areas that
turn out to be unreachable stay in the score as unseen.
"""
from __future__ import annotations

import math

import numpy as np

CELL = 0.25
SEEN_R = 0.3
SURE_SIGMA = 0.25  # m
STRIP_HALF = 1.6  # half width swept by the outer thermal bins (2.59 m * sin 45 deg = 1.83 m), minus overlap


class Coverage:
    def __init__(self, box: tuple[float, float, float, float]) -> None:
        x0, y0, x1, y1 = self.box = box
        if not (x1 - x0 > 1 and y1 - y0 > 1):
            raise ValueError("search area is empty")
        self.X, self.Y = np.meshgrid(np.arange(x0 + CELL / 2, x1, CELL), np.arange(y0 + CELL / 2, y1, CELL))
        self.seen = np.zeros(self.X.shape, bool)
        self.sigma = np.full(self.X.shape, np.inf)  # best position sigma a cell was looked at with
        self.todo: np.ndarray | None = None  # second pass: cells still to look at again
        gx = np.arange(x0 + 0.5, x1, 1.5)
        gy = np.arange(y0 + 0.5, y1, 1.5)
        self.candidates = [(float(a), float(b)) for a in gx for b in gy]
        self.deferred: list[tuple[float, float, str]] = []
        self.deferred_first: list[tuple[float, float, str]] = []

    @property
    def fraction(self) -> float:
        return float(self.seen.mean())

    def second_pass(self) -> None:
        """Start over where the first look was made without knowing well where the rover was. An error of
        half a metre leaves gaps between lanes that the map calls seen, wide enough for a small spot."""
        self.todo = self.sigma > SURE_SIGMA
        self.deferred_first, self.deferred = self.deferred, []

    def observe(self, points: np.ndarray, sigma: float = 0.0) -> None:
        for px, py in points:
            j0, i0 = int((px - self.box[0] - SEEN_R) / CELL), int((py - self.box[1] - SEEN_R) / CELL)
            sl = np.s_[max(i0, 0):max(i0 + 5, 0), max(j0, 0):max(j0 + 5, 0)]
            hit = (self.X[sl] - px) ** 2 + (self.Y[sl] - py) ** 2 <= SEEN_R ** 2
            self.seen[sl] |= hit
            self.sigma[sl] = np.where(hit, np.minimum(self.sigma[sl], sigma), self.sigma[sl])
            if self.todo is not None:
                self.todo[sl] &= ~hit

    def defer(self, p: tuple[float, float], reason: str) -> None:
        self.deferred.append((p[0], p[1], reason))

    def next_viewpoint(self, x: float, y: float, yaw: float, reach: float, free,
                       turn_rate: float = 0.2) -> tuple[float, float] | None:
        """Greedy: most newly seen area per second of turning and driving. `free(p)` filters goals,
        `turn_rate` is what the rover achieves here (rad/s)."""
        todo = ~self.seen if self.todo is None else self.todo
        if todo.mean() < 0.02:
            return None
        tx, ty = self.X[todo], self.Y[todo]
        best, pick = 0.0, None
        for gx, gy in self.candidates:
            d = math.hypot(gx - x, gy - y)
            if d < 0.8 or any((gx - a) ** 2 + (gy - b) ** 2 < 1.0 for a, b, _ in self.deferred) or not free((gx, gy)):
                continue
            h = math.atan2(gy - y, gx - x)
            along = (tx - x) * math.cos(h) + (ty - y) * math.sin(h)
            side = np.abs(-(tx - x) * math.sin(h) + (ty - y) * math.cos(h))
            gain = float(np.sum((side < STRIP_HALF) & (along > 1.6) & (along < d + 0.9 * reach))) * CELL ** 2
            if gain < 1.0:
                continue
            score = gain / (abs(math.remainder(h - yaw, 2 * math.pi)) / turn_rate + d / 0.3 + 3.0)
            if score > best:
                best, pick = score, (gx, gy)
        return pick
