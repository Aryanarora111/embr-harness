"""Pose estimate the rover can actually have: wheel distance, gyro heading, GNSS fixes.

Heading integrates the (noisy) gyro, corrected for roll and pitch. Position integrates encoder
distance along that heading, projected to the horizontal, and is corrected by GNSS with a scalar
Kalman gain from the growing odometry variance and the accuracy the receiver reports. Fixes that
disagree with the prediction by more than `gate_sigma` are rejected, unless three in a row do,
which means the odometry is the wrong one (slip).

The start pose is the surveyed pose where the operator put the rover down. Any roll while it
settles is measured by the wheels like any other motion.
"""
from __future__ import annotations

import collections
import math

from embr_twin.sensors.frames import roll_pitch
from embr_twin.sensors.gnss import GnssFix


class PoseEstimator:
    def __init__(self, odom_frac: float = 0.3, start_sigma_m: float = 0.1, gate_sigma: float = 4.0,
                 turn_frac: float = 0.5, slip_test: float = 5.0) -> None:
        self.odom_frac, self.start_sigma, self.gate = odom_frac, start_sigma_m, gate_sigma
        self.turn_frac, self.slip_test = turn_frac, slip_test
        self.reset((0.0, 0.0, 0.0))

    def reset(self, start: tuple[float, float, float], t: float = 0.0) -> None:
        self.x, self.y, self.yaw = start
        self.odom_x, self.odom_y = start[:2]
        self.var = self.start_sigma ** 2
        self.t, self.v = t, 0.0
        self._odo = (0.0, 0.0)
        self.fixes, self.rejected, self._streak = 0, 0, 0
        self._innov = collections.deque(maxlen=8)
        self.forward_m = 0.0  # signed distance of the last predict step

    def predict(self, sens) -> None:
        """One control tick of wheel and gyro data."""
        dt = sens.sim_time - self.t
        if dt <= 0:
            self.forward_m = 0.0
            return
        roll, pitch = roll_pitch(sens.imu_quat_wxyz)
        ox, oy = sens.wheel_odom_x, sens.wheel_odom_y
        dx, dy = ox - self._odo[0], oy - self._odo[1]
        a = sens.wheel_odom_yaw
        ds = dx * math.cos(a) + dy * math.sin(a)  # signed encoder distance
        self._odo, self.t = (ox, oy), sens.sim_time
        self.forward_m = ds
        if not all(map(math.isfinite, (roll, pitch, ds, *sens.imu_angvel_body))):
            self.var += (0.5 * dt) ** 2
            return
        _, q, r = sens.imu_angvel_body
        dyaw = (q * math.sin(roll) + r * math.cos(roll)) / max(math.cos(pitch), 0.2) * dt
        mid, h = self.yaw + 0.5 * dyaw, ds * math.cos(pitch)
        self.x += h * math.cos(mid)
        self.y += h * math.sin(mid)
        self.odom_x += h * math.cos(mid)
        self.odom_y += h * math.sin(mid)
        self.yaw = math.remainder(self.yaw + dyaw, 2 * math.pi)
        self.v += min(1.0, dt / 0.1) * (ds / dt - self.v)
        # Odometry error behaves like a drift, so variance grows with distance and with turning (a
        # skid-steered rover slides while it turns), not per tick. Fitted on recorded development
        # runs in simulation so that sigma matches the actual error; not measured on the rover.
        self.var += self.odom_frac ** 2 * abs(ds) + self.turn_frac ** 2 * abs(dyaw) + 1e-4 * dt

    def correct(self, fix: GnssFix | None) -> None:
        if fix is None:
            return
        s2 = self.var + fix.sigma_m ** 2
        ix, iy = fix.x - self.x, fix.y - self.y
        if ix * ix + iy * iy > self.gate ** 2 * s2:
            self.rejected += 1
            self._streak += 1
            if self._streak < 3:
                return
            self.var += ix * ix + iy * iy
            s2 = self.var + fix.sigma_m ** 2
        self._streak = 0
        # Unmodelled slip shows up as innovations that keep pointing the same way. When their mean
        # is too large for white noise, the odometry variance was too small: open it up.
        self._innov.append((ix, iy))
        n = len(self._innov)
        if n >= 5:
            m2 = (sum(i[0] for i in self._innov) ** 2 + sum(i[1] for i in self._innov) ** 2) / n ** 2
            if m2 > self.slip_test * s2 / n:
                self.var = max(self.var, 0.5 * m2)
                s2 = self.var + fix.sigma_m ** 2
                self._innov.clear()
        k = self.var / s2
        self.x += k * ix
        self.y += k * iy
        self.var *= 1 - k
        self.fixes += 1

    @property
    def pose(self) -> tuple[float, float, float]:
        return self.x, self.y, self.yaw

    @property
    def sigma_m(self) -> float:
        return math.sqrt(self.var)
