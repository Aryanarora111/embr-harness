"""Safety supervisor between every command source and the rover (requirement P6, audit P0-03/04).

It sees sensor values only (IMU attitude, lidar scan with its time stamp, wheel odometry), never
ground truth, and it can only make a request more conservative. It runs at the control rate.

Faults latch: once tripped, every request becomes zero until `reset()` or an explicit `rearm()`
that finds valid sensors again.
  * lidar missing, flagged invalid, wrong ray count, non-finite, negative, out of order, or older
    than `max_scan_age_s` -> `lidar_*` fault. A missing scan is unknown space, never clear space.
  * non-finite attitude -> `imu_invalid`; tilt above `stop_tilt_rad` -> `tilt`
Without a fault:
  * the probe sits under the chassis; while it is not stowed, every motion request becomes zero
  * tilt above `slow_tilt_rad` scales speed down in both directions
  * an obstacle in the forward corridor (body width plus margin) closer than `stop_range_m`
    blocks forward drive; turning and backing away stay possible
  * there is no rear sensor. Autonomous reverse is limited to ground the rover has just driven
    over (`reverse_credit_m`); a manual reverse is allowed at reduced speed, because the operator
    is the rear sensor.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass, field

import numpy as np

# "Unsafe tilt" in Monte Carlo statistics = the supervisor's default slow-down threshold.
UNSAFE_TILT_RAD = 0.45


@dataclass(frozen=True)
class SafetyInput:
    """Everything the supervisor may look at, one control tick."""

    t: float
    roll: float
    pitch: float
    lidar_ranges: tuple
    lidar_angles: tuple
    lidar_stamp: float
    lidar_valid: bool = True
    lidar_max_range: float = 8.0
    odom_forward_m: float = 0.0  # signed distance along the body axis since the last tick
    odom_yaw: float = 0.0
    probe_state: str = "STOWED"

    @classmethod
    def from_sensors(cls, sens, forward_m: float = 0.0) -> "SafetyInput":
        from embr_twin.sensors.frames import roll_pitch

        roll, pitch = roll_pitch(sens.imu_quat_wxyz)
        return cls(sens.sim_time, roll, pitch, tuple(sens.lidar_ranges), tuple(sens.lidar_angles),
                   sens.lidar_stamp_sim, bool(sens.lidar_valid), sens.lidar_max_range, forward_m, sens.wheel_odom_yaw,
                   sens.probe_state)


@dataclass(frozen=True)
class _Fan:
    """What only depends on where the rays point. The sensor sends the same angles with every scan."""

    sin: np.ndarray
    cos: np.ndarray
    finite: bool
    ordered: bool


@functools.lru_cache(maxsize=8)
def _fan(angles: tuple) -> _Fan:
    a = np.asarray(angles, float)
    return _Fan(np.sin(a), np.cos(a), bool(np.isfinite(a).all()), not np.any(np.diff(a) <= 0))


def scan_fault(ranges, angles, stamp: float, t: float, valid: bool, max_range: float, n_rays: int,
               max_age_s: float) -> str | None:
    """Why this scan cannot be used, or None. Shared by the supervisor and the observation."""
    if not valid:
        return "lidar_dropout"
    n = len(ranges)
    if n == 0 or n != n_rays or len(angles) != n:
        return "lidar_missing_rays"
    fan = _fan(tuple(angles))
    if not (fan.finite and all(map(math.isfinite, ranges))) or min(ranges) < 0 or max(ranges) > max_range * 1.001:
        return "lidar_invalid_values"
    if not fan.ordered:
        return "lidar_ray_order"
    if not math.isfinite(stamp) or t - stamp > max_age_s:
        return "lidar_stale"
    if stamp > t + 1e-6:
        return "lidar_time_order"
    return None


@dataclass
class SafetySupervisor:
    slow_tilt_rad: float = UNSAFE_TILT_RAD
    stop_tilt_rad: float = 0.7
    stop_range_m: float = 0.6  # from the lidar; the front wheels reach about 0.35 m past it
    corridor_half_m: float = 0.55  # half body width 0.47 m + 0.08 m margin
    max_scan_age_s: float = 0.25
    n_rays: int = 21
    max_reverse_credit_m: float = 1.0
    credit_yaw_rad: float = 0.35
    manual_reverse_scale: float = 0.4
    interventions: int = 0
    fault: str | None = None
    fault_time: float | None = None
    events: list = field(default_factory=list)

    def reset(self) -> None:
        self.interventions, self.fault, self.fault_time = 0, None, None
        self.reverse_credit_m, self._credit_yaw, self._last_stamp = 0.0, 0.0, -math.inf
        self.reason: str | None = None
        self.events = []

    __post_init__ = reset

    def check(self, s: SafetyInput) -> str | None:
        if not (math.isfinite(s.roll) and math.isfinite(s.pitch) and math.isfinite(s.t)):
            return "imu_invalid"
        bad = scan_fault(s.lidar_ranges, s.lidar_angles, s.lidar_stamp, s.t, s.lidar_valid, s.lidar_max_range,
                         self.n_rays, self.max_scan_age_s)
        if bad:
            return bad
        if s.lidar_stamp < self._last_stamp - 1e-9:
            return "lidar_time_order"
        if max(abs(s.roll), abs(s.pitch)) > self.stop_tilt_rad:
            return "tilt"
        return None

    def trip(self, reason: str, t: float) -> None:
        if self.fault is None:
            self.fault, self.fault_time = reason, t
            self.events.append({"t": t, "event": "fault", "reason": reason})

    def rearm(self, s: SafetyInput) -> bool:
        """Clear a latched fault only if the sensors are valid right now. The operator must ask."""
        self._last_stamp = -math.inf
        if self.check(s) is not None:
            return False
        self.events.append({"t": s.t, "event": "rearm", "reason": self.fault})
        self.fault, self.fault_time, self.reverse_credit_m = None, None, 0.0
        return True

    def filter(self, vx: float, wz: float, s: SafetyInput, manual: bool = False) -> tuple[float, float]:
        """The allowed request. `reason` says why it differs from what was asked."""
        self.reason = None
        self._track_reverse(s)
        bad = self.check(s)
        if bad:
            self.trip(bad, s.t)
        else:
            self._last_stamp = s.lidar_stamp
        if self.fault:
            self.reason = self.fault
            return 0.0, 0.0
        if not (math.isfinite(vx) and math.isfinite(wz)):
            self.reason = "nonfinite_request"
            return 0.0, 0.0
        if s.probe_state != "STOWED":
            self.reason = "probe_out"
            return 0.0, 0.0
        out = vx
        if max(abs(s.roll), abs(s.pitch)) > self.slow_tilt_rad:
            out, self.reason = 0.4 * out, "tilt_slow"
        if out > 0:
            r, fan = np.asarray(s.lidar_ranges), _fan(s.lidar_angles)
            wide = np.abs(r * fan.sin) < self.corridor_half_m
            ahead = r[wide] * fan.cos[wide]
            if ahead.size and ahead.min() < self.stop_range_m:
                out, self.reason = 0.0, "obstacle_ahead"
        elif out < 0:
            if manual:
                out, self.reason = self.manual_reverse_scale * out, "manual_reverse_slow"
            elif self.reverse_credit_m <= 0:
                out, self.reason = 0.0, "rear_unseen"
        return out, wz

    def _track_reverse(self, s: SafetyInput) -> None:
        turn = abs(math.remainder(s.odom_yaw - self._credit_yaw, 2 * math.pi))
        if turn > self.credit_yaw_rad:
            self.reverse_credit_m, self._credit_yaw = 0.0, s.odom_yaw
        self.reverse_credit_m = max(0.0, min(self.max_reverse_credit_m, self.reverse_credit_m + s.odom_forward_m))
        if s.odom_forward_m > 0 and self.reverse_credit_m < 0.05:
            self._credit_yaw = s.odom_yaw
