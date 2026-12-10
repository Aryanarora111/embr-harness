"""Pose estimate the rover can actually have: wheel odometry fused with a noisy GNSS fix.

Skid-steer wheel odometry alone drifts quickly on slopes and loose ground (Monte Carlo on
2026-12-10: several metres within a minute), so a GNSS receiver is modelled: a fix every
1/rate_hz seconds = true position + Gaussian noise (sigma from the scene prior, larger under
canopy is not yet modelled). Fusion is a constant-gain complementary filter. Heading comes
from odometry/IMU yaw.
"""
from __future__ import annotations

import math

import numpy as np


class PoseEstimator:
    def __init__(self, gnss_sigma_m: float = 1.0, rate_hz: float = 1.0, gain: float = 0.25,
                 rng: np.random.Generator | None = None) -> None:
        self.sigma, self.period, self.gain = gnss_sigma_m, 1.0 / rate_hz, gain
        self.rng = rng or np.random.default_rng(0)
        self.reset((0.0, 0.0, 0.0))

    def reset(self, spawn: tuple[float, float, float]) -> None:
        self.spawn = spawn
        self.x, self.y = spawn[0], spawn[1]
        self._last_odo = None
        self._since_fix = 0.0
        self.fixes = 0

    def _odo_world(self, sens) -> tuple[float, float]:
        c, s = math.cos(self.spawn[2]), math.sin(self.spawn[2])
        return c * sens.wheel_odom_x - s * sens.wheel_odom_y, s * sens.wheel_odom_x + c * sens.wheel_odom_y

    def update(self, sens, dt: float, true_xy: tuple[float, float] | None) -> tuple[float, float, float]:
        ox, oy = self._odo_world(sens)
        if self._last_odo is not None:
            self.x += ox - self._last_odo[0]
            self.y += oy - self._last_odo[1]
        self._last_odo = (ox, oy)
        self._since_fix += dt
        if true_xy is not None and self.sigma is not None and self._since_fix >= self.period:
            self._since_fix = 0.0
            gx = true_xy[0] + self.rng.normal(0, self.sigma)
            gy = true_xy[1] + self.rng.normal(0, self.sigma)
            self.x += self.gain * (gx - self.x)
            self.y += self.gain * (gy - self.y)
            self.fixes += 1
        return self.x, self.y, self.spawn[2] + sens.wheel_odom_yaw
