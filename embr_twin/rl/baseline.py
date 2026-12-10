"""Classical baseline: head for the goal, steer around what the lidar sees.

Uses only the goal vector and the 21-ray lidar fan (never the true terrain). It picks the
free ray closest to the goal bearing, slows when anything is near ahead, and turns in place
when the front is blocked. RL has to beat it on the same seeds (gates G_rl_curriculum /
G_hybrid); otherwise the learned policy adds nothing.
"""
from __future__ import annotations

import math

import numpy as np

LIDAR_FOV = math.radians(120.0)


class HeadingController:
    def __init__(self, k_turn: float = 2.0, slow_angle: float = 0.6, clear_frac: float = 0.35,
                 stop_frac: float = 0.15, lidar: slice | None = slice(56, 77)) -> None:
        self.k_turn, self.slow_angle = k_turn, slow_angle
        self.clear_frac, self.stop_frac, self.lidar = clear_frac, stop_frac, lidar

    def predict(self, obs: np.ndarray, deterministic: bool = True):
        gx, gy = float(obs[0]), float(obs[1])
        bearing = math.atan2(gy, gx)
        target = bearing
        ahead_clear = 1.0
        if self.lidar is not None and len(obs) >= self.lidar.stop:
            r = np.asarray(obs[self.lidar], dtype=float)
            ang = np.linspace(-LIDAR_FOV / 2, LIDAR_FOV / 2, len(r))
            dist_goal = float(obs[2]) * 25.0
            ahead_clear = float(r[np.abs(ang) < 0.35].min())
            free = r > min(self.clear_frac, 0.9 * dist_goal / 8.0)
            # widen obstacles by one ray each side so the body fits
            free = free & np.roll(free, 1) & np.roll(free, -1)
            if not free.any():
                target = math.copysign(math.pi / 2, bearing or 1.0)
            elif abs(bearing) < LIDAR_FOV / 2:
                target = float(ang[free][np.argmin(np.abs(ang[free] - bearing))])
        wz = float(np.clip(self.k_turn * target, -1.0, 1.0))
        vx = float(np.clip(math.cos(target), 0.0, 1.0)) if abs(target) < self.slow_angle else 0.0
        if ahead_clear < self.stop_frac:
            vx = 0.0
        else:
            # Do not crawl: the upstream wheel loop is proportional-only, so a slow command on a
            # slope gives too little torque and the rover stalls (seen in Monte Carlo, 2026-12-10).
            vx *= max(0.7, min(1.0, ahead_clear / self.clear_frac))
        return np.array([vx, wz], dtype=np.float32), None
