"""Turning and stopping on a slope with one motor per pod."""
import math

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


def _sim(slope, yaw, independent=True):
    from dataclasses import replace

    from embr_twin.checks.rover_traces import ramp
    from embr_twin.control.drive_loop import DriveLoop
    from embr_twin.rover.config import RoverConfig
    from embr_twin.sim.terrain_sim import TerrainSim

    ts = TerrainSim(ramp(slope), rover=replace(RoverConfig.load("embr_estimated"), independent_pods=independent),
                    extra_overrides={"floor_friction": (0.6, 0.005, 0.0001)})
    ts.reset(0.0, 0.0, math.radians(yaw))
    return ts, DriveLoop(ts.params)


def _run(ts, loop, vx, wz, seconds):
    dt, turned, last = 1.0 / ts.params.control_hz, 0.0, ts.sim.snapshot()[0].yaw
    for _ in range(int(seconds / dt)):
        ts.drive(*loop.step(vx, wz, ts.sim.snapshot()[1], dt), loop.counter)
        ts.sim.step_control_tick()
        now = ts.sim.snapshot()[0].yaw
        turned, last = turned + math.remainder(now - last, 2 * math.pi), now
    return math.degrees(turned)


@pytest.mark.parametrize("yaw,wz", [(0, 0.45), (0, -0.45), (180, 0.45), (180, -0.45)])  # facing up, facing down
def test_independent_pods_turn_where_paired_ones_are_stuck(yaw, wz):
    paired, free = (_run(*_sim(15.0, yaw, k), 0.0, wz, 4.0) * math.copysign(1, wz) for k in (False, True))
    assert paired < 10 and free > 40


def test_level_ground_and_straight_driving_are_as_before():
    for slope, vx, wz in ((0.0, 0.0, 0.45), (15.0, 0.3, 0.0)):
        end = []
        for k in (False, True):
            ts, loop = _sim(slope, 0.0, k)
            _run(ts, loop, vx, wz, 2.0)
            end.append(ts.sim.data.qpos.copy())
        assert np.array_equal(*end)


def test_a_stop_holds_on_twenty_degrees():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    ts, loop = _sim(20.0, 0.0)
    _run(ts, loop, 0.3, 0.0, 2.0)
    a = np.array(ts.sim.snapshot()[0].root_pos)
    _run(ts, loop, 0.0, 0.0, 10.0)
    assert np.linalg.norm(np.array(ts.sim.snapshot()[0].root_pos) - a) < 0.1
    # The environment stops the same way: coast() keeps the speed loop alive.
    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None))
    env.reset(seed=3_000_000)
    env.drive.iv = 0.123
    env.coast()
    assert env.drive.iv != 0.0


def test_a_heading_that_does_not_follow_does_not_stop_one_side():
    """A rover asked to steer while it climbs, whose nose does not come round: the correction may not grow until the inner
    wheels stand still, because then only half of them push."""
    from types import SimpleNamespace

    from embr_local_sim.model import RobotParams
    from embr_twin.control.drive_loop import DriveLoop

    p = RobotParams()
    loop, wheel = DriveLoop(p), 0.3 / p.wheel_radius / p.hinge_from_ground_speed
    climb, level = [SimpleNamespace(encoder_vel=dict.fromkeys("abcd", wheel), imu_angvel_body=(0.0, 0.0, 0.0),
                                    imu_quat_wxyz=(math.cos(a), 0.0, -math.sin(a), 0.0)) for a in (math.radians(6.0), 0.0)]
    for _ in range(2000):
        _, w = loop.step(0.3, 0.4, climb, 0.02)
    assert 0.0 < w <= 2.0 * (1.0 - loop.KEEP_PUSHING) * 0.3 / p.wheel_separation + 1e-9
    for _ in range(2000):
        _, w = loop.step(0.0, 0.4, climb, 0.02)
    assert w > 1.0  # turning on the spot keeps all of its authority
    for _ in range(2000):
        _, w = loop.step(0.3, 0.4, level, 0.02)
    assert w > 1.0  # and so does a curve on level ground
