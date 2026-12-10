"""Swappable drivetrain: torque and gear ratio are data, not code."""
import pytest

from embr_twin.rover.config import DrivetrainSpec, RoverConfig
from embr_twin.tests.conftest import needs_sim


def test_presets_load():
    names = RoverConfig.presets()
    assert {"upstream_default", "maxon_ec_i52_gpx52_21"} <= set(names)
    for n in names:
        RoverConfig.load(n)


def test_maxon_numbers_follow_registry():
    dt = RoverConfig.load("maxon_ec_i52_gpx52_21").drivetrain
    assert dt.wheel_torque_nm() == pytest.approx(0.972 * (20700 / 988) * 0.92, rel=1e-6)
    assert dt.wheel_speed_rad_s() == pytest.approx(3800 * 2 * 3.141592653589793 / 60 / (20700 / 988), rel=1e-6)


def test_gear_limit_clamps_and_swap_is_one_line():
    rc = RoverConfig.load("maxon_ec_i52_gpx52_21").with_drivetrain(gear_ratio=40.0)
    assert rc.drivetrain.gear_ratio == 40.0
    assert rc.drivetrain.wheel_torque_nm() == 22.5  # GPX52 continuous limit
    assert "gear_ratio=40.0" in rc.name


def test_invalid_drivetrain_rejected():
    with pytest.raises(ValueError):
        DrivetrainSpec(motor_torque_nm=1, motor_speed_rad_s=100, gear_ratio=0)
    with pytest.raises(ValueError):
        DrivetrainSpec(motor_torque_nm=1, motor_speed_rad_s=100, gear_ratio=10, gear_efficiency=1.5)


@needs_sim
def test_overrides_map_onto_upstream_params():
    rc = RoverConfig.load("maxon_ec_i52_gpx52_21").with_drivetrain(gear_ratio=30.0)
    ov = rc.param_overrides()
    assert ov["max_wheel_torque"] == pytest.approx(rc.drivetrain.wheel_torque_nm())
    assert ov["max_vx"] <= 1.0
    assert RoverConfig.load("upstream_default").param_overrides() == {}
