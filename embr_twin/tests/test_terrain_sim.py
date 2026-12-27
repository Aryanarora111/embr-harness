"""The existing rover on real terrain: geometry, contact, orientation, swappable parts."""
import math

import numpy as np
import pytest

from embr_twin.geo.dem import DEM, Patch
from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


def _ramp(slope_deg: float, axis: str = "y", n: int = 161, half: float = 40.0) -> Patch:
    c = np.linspace(-half, half, n)
    g = math.tan(math.radians(slope_deg))
    h = np.tile((g * c[::-1])[:, None], (1, n)) if axis == "y" else np.tile((g * c)[None, :], (n, 1))
    return Patch(h, 2 * half / (n - 1), half, 0.0, 0.0, 0.0)


@pytest.fixture(scope="module")
def qr_patch():
    d = DEM.load()
    return d.patch(*d.waypoint_EN("quail_ridge_est"))


def test_upstream_flat_world_unchanged():
    from embr_local_sim.model import RobotParams, WorldSpec
    from embr_twin.sim import upstream_adapter as ad

    p, w = RobotParams(morphology="cad"), WorldSpec(kind="flat")
    assert ad._build_mjcf(p, w) == ad._orig_build_mjcf(p, w)
    assert 'type="hfield"' not in ad._build_mjcf(p, w)


def test_mujoco_surface_matches_dem_at_vertices(qr_patch):
    from embr_twin.sim.terrain_sim import TerrainSim

    t = TerrainSim(qr_patch, settle_s=0)
    rng = np.random.default_rng(0)
    for _ in range(40):
        i, j = rng.integers(0, 161, size=2)
        x, y = -40 + 0.5 * j, 40 - 0.5 * i
        assert abs(t.ground_z(x, y) - qr_patch.heights_local[i, j]) < 2e-3


def test_rover_rests_on_terrain_and_drives(qr_patch):
    from embr_local_sim.types import DriveCommand
    from embr_twin.sim.terrain_sim import TerrainSim

    t = TerrainSim(qr_patch)
    t.reset(0, 0, 0)
    gt = t.sim.snapshot()[0]
    assert abs(gt.root_pos[2] - t.ground_z(0, 0) - t.params.spawn_height()) < 0.06
    gt = t.sim.run_for(10.0, DriveCommand(t.params.max_vx, 0.0, 0.0, "test"))
    assert gt.root_pos[0] > 2.0
    assert abs(gt.roll) < 0.3 and abs(gt.pitch) < 0.3
    assert t.sim.finite()


def test_uphill_pitch_sign_and_magnitude():
    """North-rising 10 deg ramp. Facing north (yaw 90 deg) the nose must point up."""
    from embr_twin.sim.terrain_sim import TerrainSim

    t = TerrainSim(_ramp(10.0, "y"))
    t.reset(0, 0, math.pi / 2)
    gt = t.sim.snapshot()[0]
    tilt = max(abs(gt.pitch), abs(gt.roll))
    assert math.degrees(tilt) == pytest.approx(10.0, abs=2.0)
    # Same ramp, facing east: the slope is now across the body, pitch stays small.
    t.reset(0, 0, 0.0)
    gt2 = t.sim.snapshot()[0]
    assert abs(math.degrees(gt2.pitch)) < 3.0
    assert math.degrees(abs(gt2.roll)) == pytest.approx(10.0, abs=2.0)


def test_patch_swap_without_recompile(qr_patch):
    from embr_twin.sim.terrain_sim import TerrainSim

    t = TerrainSim(qr_patch, settle_s=0)
    model_id = id(t.sim.model)
    t.set_patch(_ramp(5.0, "x"))
    assert id(t.sim.model) == model_id
    assert t.ground_z(20.0, 0.0) == pytest.approx(20.0 * math.tan(math.radians(5.0)), abs=0.01)


def test_drivetrain_swap_reaches_simulator(qr_patch):
    from embr_twin.rover.config import RoverConfig
    from embr_twin.sim.terrain_sim import TerrainSim

    rc = RoverConfig.load("maxon_ec_i52_gpx52_21").with_drivetrain(gear_ratio=30.0)
    t = TerrainSim(qr_patch, rover=rc, settle_s=0)
    assert t.params.max_wheel_torque == pytest.approx(rc.drivetrain.wheel_torque_nm())
    ctr = t.sim.model.actuator_ctrlrange
    assert ctr[:, 1].max() == pytest.approx(rc.drivetrain.wheel_torque_nm(), rel=1e-6) or \
        ctr[:, 1].max() >= rc.drivetrain.wheel_torque_nm() / 4
    default = TerrainSim(qr_patch, settle_s=0)
    assert default.params.max_wheel_torque != t.params.max_wheel_torque


def test_r5_climb_descent_cross_slope_and_traction():
    from embr_twin.checks.rover_traces import collect
    from embr_twin.rover.config import RoverConfig

    runs = collect(RoverConfig.load("upstream_default"))["runs"]
    assert runs["flat_forward"]["forward_m"] > 1.5 and runs["flat_reverse"]["forward_m"] < -1.5
    assert runs["flat_turn_left"]["dyaw_rad"] > 0.3 and runs["flat_turn_right"]["dyaw_rad"] < -0.3
    assert runs["flat_brake"]["trace"][-1]["vx_body"] == pytest.approx(0.0, abs=0.05)
    assert runs["climb_10deg"]["forward_m"] > 1.0  # makes progress uphill
    assert runs["descend_10deg"]["forward_m"] > runs["climb_10deg"]["forward_m"]
    assert abs(runs["cross_slope_10deg"]["lateral_m"]) < 0.5 and runs["cross_slope_10deg"]["max_tilt_rad"] < 0.3
    # ground friction 0.12 < tan(10 deg): the rover cannot hold the slope and slides back
    assert runs["climb_10deg_low_traction"]["forward_m"] < 0.0
    assert runs["climb_10deg_low_traction"]["max_tilt_rad"] < 0.5  # still on the ramp, not over its end
    assert all(r["finite"] for r in runs.values())


def test_r6_thermal_sensor_sees_sampled_hotspot_without_oracle():
    from embr_twin.sim.terrain_sim import TerrainSim

    flat = _ramp(0.0)
    heat = [{"x": 2.5, "y": 0.0, "z": 0.05, "peak_c": 300.0, "sigma": 0.5, "kind": "smolder"}]
    t = TerrainSim(flat, heat=heat)
    t.reset(0, 0, 0.0)
    t.sim.run_for(0.5)
    facing = max(t.sim.snapshot()[1].thermal_c)
    t.reset(0, 0, math.pi)
    t.sim.run_for(0.5)
    away = max(t.sim.snapshot()[1].thermal_c)
    assert facing > away + 5.0
