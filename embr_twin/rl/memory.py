"""What a driving policy remembers between steps, as extra observation values.

One lidar scan covers 120 degrees, once. A network without memory forgets a tree as soon as it
turns away, and cannot tell that it has been pushing against a rock for three seconds. This keeps
both facts and hands them over as a fixed-size vector. Input is a MissionView, so sensors only.

Layout (51 values, all roughly in [-1, 1]):
    24  distance to the nearest remembered obstacle per 15 degree sector around the body (/8 m)
    12  distance to the nearest remembered stall spot per 30 degree sector (/8 m)
     2  last request (forward, turn)
     3  why safety changed it: obstacle ahead, rear unseen, tilt
     7  wheel distance over 3 s; wheel distance and position change over 8 s; heading change over
        3 s; position change over 15 s; position uncertainty; elapsed time (/150 s)
     3  how the rover answers: mean forward and turn request over 3 s, position change over 3 s.
        Next to the wheel distance and heading change this shows weak motors, slip, slopes that
        push it downhill and slow commands, so a policy can adapt to the rover it is on.
"""
from __future__ import annotations

import collections
import math

import numpy as np

N_OBSTACLE, N_STALL, N_SCALAR = 24, 12, 15
SIZE = N_OBSTACLE + N_STALL + N_SCALAR
# Positions that hold what the policy itself asked for (last request, mean request over 3 s).
REQUEST_INPUTS = tuple(N_OBSTACLE + N_STALL + k for k in (0, 1, 12, 13))
RANGE_M = 8.0
CELL_M = 0.25
FORGET_S = 60.0  # the position estimate drifts, so old points end up in the wrong place
LIDAR_X_M = 0.333  # lidar ahead of the body origin
REASONS = ("obstacle_ahead", "rear_unseen", "tilt_slow")


class DrivingMemory:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.points: dict[tuple[int, int], tuple[float, float, float]] = {}  # cell -> x, y, last seen
        self.stalls: list[tuple[float, float]] = []
        self.trail = collections.deque(maxlen=76)  # t, x, y, yaw, wheel distance, forward and turn request
        self.t0: float | None = None
        self._stall_after = 0.0

    def update(self, view, request: tuple[float, float]) -> np.ndarray:
        """Call once per action period with the request that was just executed."""
        self.t0 = view.t if self.t0 is None else self.t0
        self.trail.append((view.t, view.x, view.y, view.yaw, view.odom_total_m, *request))
        self._see(view)
        self._note_stall(view)
        scalars = [request[0], request[1], *(float(view.safety_reason == r) for r in REASONS)]
        a, b, c = self._ago(view.t, 3.0), self._ago(view.t, 8.0), self._ago(view.t, 15.0)
        scalars += [view.odom_total_m - a[4], (view.odom_total_m - b[4]) / 3.0,
                    math.hypot(view.x - b[1], view.y - b[2]) / 3.0, math.remainder(view.yaw - a[3], 2 * math.pi),
                    math.hypot(view.x - c[1], view.y - c[2]) / 5.0, view.pose_sigma_m, (view.t - self.t0) / 150.0]
        recent = [h for h in self.trail if h[0] > a[0]] or [self.trail[-1]]
        scalars += [sum(h[5] for h in recent) / len(recent), sum(h[6] for h in recent) / len(recent),
                    math.hypot(view.x - a[1], view.y - a[2])]
        near = _sectors([p[:2] for p in self.points.values()], view, N_OBSTACLE)
        return np.concatenate([near, _sectors(self.stalls, view, N_STALL), scalars])

    def _ago(self, t: float, s: float):
        return next(h for h in self.trail if h[0] >= t - s - 1e-6)

    def _see(self, v) -> None:
        if not v.lidar_valid:
            return
        lx, ly = v.x + LIDAR_X_M * math.cos(v.yaw), v.y + LIDAR_X_M * math.sin(v.yaw)
        ang, r = v.lidar_angles, v.lidar_ranges
        if self.points:  # drop points the rays now pass through, and stale ones
            keys = list(self.points)
            p = np.array([self.points[k] for k in keys])
            dx, dy = p[:, 0] - lx, p[:, 1] - ly
            d = np.hypot(dx, dy)
            rel = (np.arctan2(dy, dx) - v.yaw + math.pi) % (2 * math.pi) - math.pi
            step = ang[1] - ang[0]
            k = np.clip(np.rint((rel - ang[0]) / step).astype(int), 0, len(ang) - 1)
            gone = (np.abs(rel - ang[k]) < 0.5 * step) & (d < r[k] - 0.5) & (d * np.abs(rel - ang[k]) < 0.15)
            for i in np.flatnonzero(gone | (v.t - p[:, 2] > FORGET_S)):
                del self.points[keys[i]]
        for i in np.flatnonzero(r < v.lidar_max_range * 0.98):
            x, y = lx + r[i] * math.cos(v.yaw + ang[i]), ly + r[i] * math.sin(v.yaw + ang[i])
            self.points[round(x / CELL_M), round(y / CELL_M)] = (x, y, v.t)

    def _note_stall(self, v) -> None:
        """Asked to drive forward for 3 s and the wheels hardly turned: something is in the way."""
        a = self._ago(v.t, 3.0)
        if v.t < self._stall_after or v.t - a[0] < 2.8 or v.odom_total_m - a[4] > 0.12:
            return
        if all(h[5] > 0.3 for h in self.trail if h[0] > a[0]):
            self.stalls = (self.stalls + [(v.x + 0.75 * math.cos(v.yaw), v.y + 0.75 * math.sin(v.yaw))])[-8:]
            self._stall_after = v.t + 3.0


def _sectors(points, v, n: int) -> np.ndarray:
    out = np.ones(n)
    if points:
        p = np.asarray(points)
        dx, dy = p[:, 0] - v.x, p[:, 1] - v.y
        k = np.floor(((np.arctan2(dy, dx) - v.yaw) % (2 * math.pi)) / (2 * math.pi) * n).astype(int) % n
        np.minimum.at(out, k, np.hypot(dx, dy) / RANGE_M)
    return out
