"""The quicker control tick must give the same bits as upstream's own, state and sensors alike."""
import dataclasses

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim

CLOCK = {"wall_time", "stamp_wall", "watchdog_age_wall", "real_time_factor", "physics_step_latency_s"}  # depend on the computer
NO_THERMAL = {"contacts", "thermal_c", "lump_c"}  # left out when training


def drive_both(rover, seed, steps, **fast):
    from embr_twin.autonomy.planner import LocalPlanner
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    envs = [QuailRidgeNavEnv(EnvConfig(rover=rover, **kw)) for kw in ({"upstream_ticks": True}, fast)]
    planners = [LocalPlanner(), LocalPlanner()]
    np.testing.assert_array_equal(*[e.reset(seed=seed)[0] for e in envs])
    for k in range(steps):
        a = [p.act(e.view()) for p, e in zip(planners, envs)]
        assert a[0] == a[1]
        # The planner alone would hardly turn or reverse, so every third second is a different request.
        (o1, r1, t1, _, _), (o2, r2, t2, _, _) = [e.step((-0.6, 0.8) if k % 15 > 11 else a[0]) for e in envs]
        np.testing.assert_array_equal(o1, o2)
        assert (r1, t1) == (r2, t2)
        yield envs
        if t1:
            break


@pytest.mark.parametrize("compiled", [True, False])
@pytest.mark.parametrize("rover, seed", [("upstream_default", 3_000_004), ("maxon_limited_2nm", 3_000_011), ("budget:embr_cad_v1", 3_000_010)])
@pytest.mark.parametrize("training", [False, True])
def test_same_bits_as_upstream(rover, seed, training, compiled, monkeypatch):
    from embr_twin.sim import wheel_loop

    if compiled:
        pytest.importorskip("numba")
    else:
        monkeypatch.setattr(wheel_loop, "load", lambda: None)
    near = 8.0
    for envs in drive_both(rover, seed, 60, fast_ticks=training):
        a, b = [e._tsim.sim for e in envs]
        assert np.array_equal(a.data.qpos, b.data.qpos) and np.array_equal(a.data.qvel, b.data.qvel)
        skip = CLOCK | (NO_THERMAL if training else set())
        for x, y in zip(a.snapshot(), b.snapshot()):
            assert [f.name for f in dataclasses.fields(x) if f.name not in skip and getattr(x, f.name) != getattr(y, f.name)] == []
        near = min(near, min(a.snapshot()[1].lidar_ranges))
    assert near < 8.0, "the lidar never saw anything, so this drive proves nothing about it"


def test_the_compiled_loop_leaves_other_simulations_alone():
    """MuJoCo's control hook is shared by the whole process."""
    pytest.importorskip("numba")
    import mujoco

    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=3_000_004)
    env.step((1.0, 0.0))
    assert mujoco.get_mjcb_control() is None
    d = mujoco.MjData(env._tsim.sim.model)
    d.ctrl[:] = 0.125
    from embr_twin.sim import wheel_loop

    mujoco.set_mjcb_control(wheel_loop.load().hook)
    try:
        mujoco.mj_step(env._tsim.sim.model, d)
    finally:
        mujoco.set_mjcb_control(None)
    assert (d.ctrl == 0.125).all()


def test_fast_ticks_refuse_missions():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    with pytest.raises(ValueError, match="thermal"):
        QuailRidgeNavEnv(EnvConfig(task="mission", fast_ticks=True)).reset(seed=0)
