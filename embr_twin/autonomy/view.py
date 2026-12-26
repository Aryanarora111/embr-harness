"""MissionView: everything autonomy may know, in one frozen object (constitution rule 7).

Built by the environment from sensor packets, the estimator and declared operator inputs (goal,
pre-mission map, home). It holds no reference to the simulator, the scene or the true pose.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class MissionView:
    t: float
    x: float
    y: float
    yaw: float
    pose_sigma_m: float
    roll: float
    pitch: float
    speed: float  # m/s from the wheels, signed
    yaw_rate: float
    odom_total_m: float  # wheel distance driven, unsigned
    odom_x: float  # same as x, y but without position-fix corrections: drifts, never jumps
    odom_y: float
    gnss_fix: Any  # latest GnssFix or None
    lidar_ranges: np.ndarray
    lidar_angles: np.ndarray
    lidar_valid: bool
    lidar_max_range: float
    thermal_c: np.ndarray
    thermal_angles: np.ndarray
    thermal_range_m: np.ndarray  # distance of each reading, known from the sensor setup and the lidar
    ambient_c: float
    probe_state: str
    probe_c: float
    probe_valid: bool
    probe_x: float  # mounting: probe tip ahead of the body origin, metres
    prior_map: Any  # Patch the rover was given before the mission (belief, not truth)
    goal: tuple[float, float]
    safety_reason: str | None
    safety_fault: str | None
    max_vx: float
    max_wz: float
    battery_left: float | None = None  # ESTIMATED share of the usable energy; None: nobody knows


def choose_action(policy, env, obs) -> np.ndarray:
    """One request from any controller: view-based (`act`) or observation-based (`predict`)."""
    if hasattr(policy, "act"):
        return np.asarray(policy.act(env.view()), dtype=np.float32)
    return policy.predict(obs, deterministic=True)[0]


def start_episode(policy) -> None:
    if hasattr(policy, "reset"):
        policy.reset()
