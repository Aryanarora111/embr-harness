"""Wheel controller that can ask the front and the rear pod of one side for different speeds.

EMBR has one motor per track pod. Upstream drives both pods of a side alike, which is all a level turn needs. On a
slope it is not enough: facing up or down the hill, the side that is driven downhill hardly slips, so its pods grip
sideways and hold the rover's heading. Spinning those two pods against each other lets that grip go while their pushes
cancel. Everything else (limits, acceleration, deadman) is upstream's.
"""
from __future__ import annotations

from embr_local_sim.controls import VelocityController, _slew, saturate_twist
from embr_local_sim.types import LEFT_WHEELS, WHEEL_JOINTS


class PodController(VelocityController):
    counter: tuple[float, float] = (0.0, 0.0)  # m/s, left and right: added to the front pod, taken from the rear

    def reset(self) -> None:
        super().reset()
        self.counter = (0.0, 0.0)

    def torque_command(self, joint_vel: dict[str, float], *, dt: float) -> dict[str, float]:
        if self.target_wz == 0.0 or not any(self.counter):
            return super().torque_command(joint_vel, dt=dt)
        p, tau = self.params, {}
        vx, wz = saturate_twist(self.target_vx, self.target_wz, p)
        half, scale = 0.5 * p.wheel_separation, p.hinge_from_ground_speed / p.wheel_radius
        for name in WHEEL_JOINTS:
            side, way = (0, -1.0) if name in LEFT_WHEELS else (1, 1.0)
            want = (vx + way * wz * half + (1.0 if "front" in name else -1.0) * self.counter[side]) * scale
            self.slewed_wheel[name] = _slew(self.slewed_wheel[name], want, p.max_wheel_accel * dt)
            err = self.slewed_wheel[name] - joint_vel.get(name, 0.0)
            tau[name] = max(-p.max_wheel_torque, min(p.max_wheel_torque, p.velocity_kp * err))
        return tau
