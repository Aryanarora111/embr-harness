"""Safety supervisor that sits between every policy and the rover (requirement P6).

It sees only sensor-derived values (IMU attitude, lidar), never ground truth, and can only
make a command more conservative:
  * tilt above `slow_tilt_rad`: forward speed is scaled down; above `stop_tilt_rad`: no
    forward drive, turning allowed (to point back downhill)
  * anything inside `stop_range_m` in the front lidar cone: no forward drive
Each intervention is counted so evaluations can report how often the supervisor acted.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


# "Unsafe tilt" in Monte Carlo statistics = the supervisor's default slow-down threshold.
UNSAFE_TILT_RAD = 0.45


@dataclass
class SafetySupervisor:
    slow_tilt_rad: float = UNSAFE_TILT_RAD
    stop_tilt_rad: float = 0.7
    stop_range_m: float = 0.6
    front_cone_rad: float = 0.35
    interventions: int = 0

    def reset(self) -> None:
        self.interventions = 0

    def filter(self, vx: float, wz: float, roll: float, pitch: float, lidar_ranges, lidar_angles) -> tuple[float, float]:
        tilt = max(abs(roll), abs(pitch))
        out = vx
        if tilt > self.stop_tilt_rad:
            out = min(out, 0.0)
        elif tilt > self.slow_tilt_rad:
            out *= 0.4
        if len(lidar_ranges):
            r, a = np.asarray(lidar_ranges, float), np.asarray(lidar_angles, float)
            front = r[np.abs(a) < self.front_cone_rad]
            if front.size and front.min() < self.stop_range_m and out > 0:
                out = 0.0
        if not math.isclose(out, vx):
            self.interventions += 1
        return out, wz
