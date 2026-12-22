"""How an episode starts (audit P0-05A)."""
import math

import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


@pytest.mark.parametrize("slope,axis,yaw", [(0, "x", 0.0), (12, "x", 0.0), (12, "x", 2.0), (12, "y", 0.0), (12, "y", math.pi)])
def test_support_placement_touches_without_overlap_and_holds(slope, axis, yaw):
    from embr_twin.checks.rover_traces import ramp
    from embr_twin.sim.terrain_sim import TerrainSim

    ts = TerrainSim(ramp(float(slope), axis), extra_overrides={"floor_friction": (0.8, 0.005, 0.0001)})
    ts.reset(1.0, -2.0, yaw)
    r = ts.start_report
    assert r.valid and r.initial_penetration_m <= 0.001 and r.settled_penetration_m <= 0.01
    assert r.displacement_m < 0.1 and abs(r.forward_speed_m_s) < 0.02
    gt = ts.sim.snapshot()[0]
    assert abs(math.remainder(gt.yaw - yaw, 2 * math.pi)) < 0.05
    g = math.radians(slope)
    up = yaw if axis == "x" else yaw - math.pi / 2
    assert gt.pitch == pytest.approx(-math.atan(math.tan(g) * math.cos(up)), abs=math.radians(1.5))


def test_legacy_placement_still_reproduces_the_defect():
    from embr_twin.checks.reset_audit import one

    old, new = one((1_000_001, "legacy")), one((1_000_001, "support"))
    assert old["initial_penetration_m"] > 0.09 and old["tilt_rad"] > 0.9
    assert new["initial_penetration_m"] <= 0.001 and new["tilt_rad"] < 0.6 and new["estimate_error_m"] < 0.2


def test_a_start_that_slides_or_is_obstructed_is_refused():
    from embr_twin.checks.rover_traces import ramp
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.sim.terrain_sim import TerrainSim

    ts = TerrainSim(ramp(15.0), extra_overrides={"floor_friction": (0.08, 0.005, 0.0001)})
    ts.reset()
    assert ts.start_report.status == "sliding" and not ts.start_report.valid
    rock = '<geom name="obs_rock0" type="sphere" size="0.2" pos="0.3 0 0.1" contype="1" conaffinity="2" group="0"/>'
    ts = TerrainSim(ramp(0.0), objects_xml=rock)
    ts.reset()
    assert ts.start_report.status == "obstructed"
    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None))
    env.reset(seed=1)
    env.start.status = "sliding"
    assert env.step([1.0, 0.0])[4]["outcome"] == "invalid_start"  # kept as a failed attempt, not dropped
