"""Sensor readings that reach the computer late. Sensor generation only: it withholds readings, it never invents any.

A late lidar scan keeps the time stamp of the moment it was taken. The safety supervisor and the view therefore see
how old it is: past `max_scan_age_s` it is no scan at all, and what it showed is unknown space, not clear space.
"""
from __future__ import annotations

import collections
from dataclasses import replace

LIDAR = ("lidar_ranges", "lidar_angles", "lidar_hit_x", "lidar_hit_y", "lidar_hit_z", "lidar_stamp_sim", "lidar_valid", "lidar_max_range")
IMU = ("imu_quat_wxyz", "imu_angvel_body", "imu_specific_force_body")


class LateSensors:
    """Holds lidar and IMU readings back by whole control ticks. Wheel encoders are read by the motor controllers and stay on time."""

    def __init__(self, hz: float, lidar_s: float = 0.0, imu_s: float = 0.0) -> None:
        if min(lidar_s, imu_s) < 0:
            raise ValueError("a reading cannot arrive before it was taken")
        self.lidar, self.imu = int(round(lidar_s * hz)), int(round(imu_s * hz))
        self._past = collections.deque(maxlen=max(self.lidar, self.imu) + 1)

    def deliver(self, now):
        """What the computer has at this tick. Before the first late reading arrives, it still has the one from the start."""
        if self._past.maxlen == 1:
            return now
        self._past.append(now)
        late = {}
        for ticks, names in ((self.lidar, LIDAR), (self.imu, IMU)):
            if ticks:
                old = self._past[max(0, len(self._past) - 1 - ticks)]
                late.update({k: getattr(old, k) for k in names})
        return replace(now, **late)
