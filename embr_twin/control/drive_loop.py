"""Outer speed loop around the upstream wheel controller.

The upstream wheel loop is proportional only, so a zero request does not hold the rover on a
hill: at 10 deg it rolls away at about 0.1 m/s (checks/reset_audit.py), and every request sags
uphill and overspeeds downhill. This adds integral action on what the rover can measure, wheel
speed (encoders) and yaw rate (gyro). It only changes the speed request; the upstream loop still
applies the wheel torque limit, so the motors get no extra capability.

DESIGN values, tuned in simulation. A real drive needs its own identification.
"""
from __future__ import annotations

import math

from embr_twin.sensors.frames import roll_pitch


class DriveLoop:
    MAX_SPIN = 0.45  # m/s of wheel surface speed a turn may use; DESIGN
    BRAKE_S = 0.4
    KEEP_PUSHING = 0.5  # while the rover drives, its slower side keeps at least this share of the speed asked for; DESIGN
    COUNTER = 0.45  # m/s between a side's pods and their mean in a turn on a slope (control/pods.py); DESIGN
    MU_ASSUMED = 0.6  # only scales the slope compensation below; DESIGN, not a measurement

    def __init__(self, params, ki_v: float = 3.0, ki_w: float = 3.0) -> None:
        self.p, self.ki_v, self.ki_w = params, ki_v, ki_w
        # Integral authority: enough to reach the wheel torque limit at zero speed error, no more.
        self.max_iv = params.max_wheel_torque / params.velocity_kp * params.wheel_radius
        self.max_iw = 2.0 * max(self.max_iv, self.MAX_SPIN) / params.wheel_separation
        self.reset()

    def reset(self) -> None:
        self.iv = self.iw = self.stopping = 0.0
        self.was_moving = False
        self.counter = (0.0, 0.0)  # for PodController, left and right

    @staticmethod
    def _steep(pitch: float) -> float:
        return min(1.0, max(0.0, (abs(math.sin(pitch)) - 0.10) / 0.07))  # from 6 degrees, all of it at 10

    def _counter(self, vx: float, wz: float, pitch: float) -> tuple[float, float]:
        """Which side to loosen in a turn: the one driven downhill, more so the steeper the rover stands."""
        if wz == 0.0:
            return 0.0, 0.0
        amount = self.COUNTER * self._steep(pitch) * max(0.0, 1.0 - abs(vx) / 0.15)  # a turn on the spot, not a curve
        nose_up = pitch < 0
        return (amount, 0.0) if (wz > 0) == nose_up else (0.0, amount)

    def wheel_speed(self, sens) -> float:
        return self.p.hinge_from_ground_speed * self.p.wheel_radius * sum(sens.encoder_vel.values()) / len(sens.encoder_vel)

    def step(self, vx: float, wz: float, sens, dt: float) -> tuple[float, float]:
        v, w = self.wheel_speed(sens), float(sens.imu_angvel_body[2])
        pitch = roll_pitch(sens.imu_quat_wxyz)[1]
        if not (math.isfinite(v) and math.isfinite(w) and math.isfinite(pitch)):
            self.reset()
            return 0.0, 0.0
        if wz == 0.0 and vx != 0.0:
            self.iw *= 1.0 - min(1.0, 5.0 * dt)  # drive straight: do not hold a turn that has ended
        self.iw = max(-self.max_iw, min(self.max_iw, self.iw + self.ki_w * (wz - w) * dt))
        steep = self._steep(pitch)
        if vx != 0.0 and steep > 0.0:
            # A heading that does not follow must not wind up until one side stands still and the other spins: on a slope
            # that is a rover pushing with half its wheels. On the level it is how a skid-steered rover drives a curve.
            most = 2.0 * (1.0 - self.KEEP_PUSHING) * abs(vx) / self.p.wheel_separation + (1.0 / steep - 1.0) * self.max_iw
            self.iw = max(-most - wz, min(most - wz, self.iw))
        out_w = wz + self.iw
        # A skid turn makes every contact slide, and a sliding contact no longer holds the rover on
        # a slope. Its friction points against the slip, so running both sides slightly uphill gives
        # back the along-body part of gravity (nose up is negative pitch here).
        spin = 0.5 * abs(out_w) * self.p.wheel_separation if wz != 0.0 else 0.0
        target = vx - spin * math.sin(pitch) / self.MU_ASSUMED
        self.counter = self._counter(vx, wz, pitch)
        # For the first moments of a stop, keep the integral (it holds the slope) and let the
        # proportional loop brake. Integrating the braking error would overshoot and stretch the stop.
        stop = vx == 0.0 and wz == 0.0
        self.stopping = self.stopping + dt if stop else 0.0
        if not (stop and self.was_moving and self.stopping <= self.BRAKE_S and abs(v) > 0.05):
            self.iv = max(-self.max_iv, min(self.max_iv, self.iv + self.ki_v * (target - v) * dt))
        self.was_moving = self.was_moving if stop and self.stopping <= self.BRAKE_S else not stop
        return target + self.iv, out_w
