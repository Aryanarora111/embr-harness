"""Gate G_physics_terrain: the rover stands, climbs, crosses and stops because of physics, on ramps and on the real ground."""
import math

import numpy as np
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks import fixtures  # noqa: E402
from embr_twin.checks.metrics import g_physics_terrain as g  # noqa: E402
from embr_twin.checks.rover_traces import ramp  # noqa: E402
from embr_twin.sim.terrain_sim import TerrainSim  # noqa: E402


@pytest.fixture(scope="module")
def real():
    return g.real_ground()


def test_the_body_takes_the_angle_of_the_hill_with_the_right_sign():
    t = g.tilt_on_ramps()  # four slopes, facing up, down and across both ways
    assert t["pitch"] <= 1.5 and t["roll"] <= 1.5 and t["penetration"] <= 0.01, t


def test_real_ground_carries_the_rover_and_sets_its_tilt(real):
    assert real["starts"] == g.REAL_SPOTS and real["penetration"] <= 0.01 and real["nonfinite"] == 0
    assert real["median_pitch_error_deg"] <= 1.5 and real["median_roll_error_deg"] <= 1.5
    assert min(real["climb_m"]) < -0.2 and max(real["climb_m"]) > 0.2  # it went down here and up there


def test_half_the_time_step_gives_the_same_drive():
    h = g.half_step()
    assert h["nonfinite"] == 0
    for r in h["rows"]:
        assert max(r["end_rel_diff"], r["turn_rel_diff"]) <= 0.05, r
    assert abs(h["rows"][0]["turn_rad"][1]) > 0.2  # the manoeuvre really contains a turn


def test_grip_decides_who_gets_up_the_hill():
    up = g.friction()
    assert up[0.6] > 0.5 and up[0.12] < 0.0, up


def test_a_trunk_stops_the_rover_and_without_it_the_rover_goes_on():
    o = g.obstacle()
    assert o["touching"] and o["x"] < o["surface_x"], o
    ts = TerrainSim(ramp(0.0), rover=fixtures.rover())
    ts.reset(0.0, 0.0, 0.0)
    g.drive(ts, ((1.0, 0.0, 15.0),))
    assert ts.sim.snapshot()[0].root_pos[0] > o["surface_x"] + 1.0 and not ts.obstacle_contacts()


def test_a_parked_rover_keeps_its_place_on_a_slope():
    ts = TerrainSim(ramp(15.0), rover=fixtures.rover())
    ts.reset(0.0, 0.0, math.pi / 2)
    p = np.array(ts.sim.snapshot()[0].root_pos)
    g.drive(ts, ((0.0, 0.0, 10.0),))
    assert np.linalg.norm(np.array(ts.sim.snapshot()[0].root_pos) - p) < 0.05


def test_a_swapped_slope_sign_would_be_caught(monkeypatch):
    monkeypatch.setattr(g, "ramp", lambda deg, axis="x": ramp(-deg, axis))
    monkeypatch.setattr(g, "SLOPES_DEG", (10.0,))
    assert g.tilt_on_ramps()["pitch"] > 10
