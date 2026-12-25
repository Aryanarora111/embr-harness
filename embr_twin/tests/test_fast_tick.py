"""The training speed-up must not change what the rover does or what a driving policy sees."""
import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


@pytest.mark.parametrize("rover", ["upstream_default", "maxon_limited_2nm", "budget:embr_cad_v1"])
def test_fast_ticks_give_the_same_drive(rover):
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    envs = [QuailRidgeNavEnv(EnvConfig(scene_prior="quail_ridge_dtm_v1", rover=rover, fast_ticks=f)) for f in (False, True)]
    first = [e.reset(seed=3_000_004)[0] for e in envs]
    np.testing.assert_allclose(first[0], first[1], atol=1e-6)
    rng, near = np.random.default_rng(0), 1.0
    for k in range(60):
        if k % 10 == 0:
            act = rng.uniform(-0.3, 1.0), rng.uniform(-1.0, 1.0)
        (o1, r1, t1, _, i1), (o2, r2, t2, _, i2) = [e.step(act) for e in envs]
        np.testing.assert_allclose(o1, o2, atol=1e-6)
        assert r1 == pytest.approx(r2, abs=1e-9) and t1 == t2 and i1["obstacle_contacts"] == i2["obstacle_contacts"]
        near = min(near, o1[-21:].min())
        if t1:
            break
    assert near < 1.0, "the lidar never saw anything, so this drive proves nothing about it"
    q = [e._tsim.sim.data.qpos for e in envs]
    np.testing.assert_allclose(q[0], q[1], atol=1e-9)


def test_fast_ticks_refuse_missions():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    with pytest.raises(ValueError, match="thermal"):
        QuailRidgeNavEnv(EnvConfig(task="mission", fast_ticks=True)).reset(seed=0)
