"""Gate G_robot_reusable: the same rover, to the last body and sensor, in the rover team's room and on the hill."""
import dataclasses

import numpy as np
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks import fixtures  # noqa: E402
from embr_twin.checks.metrics import g_robot_reusable as g  # noqa: E402


@pytest.fixture(scope="module")
def both():
    rover = fixtures.rover()
    return {k: g.rover_facts(f(rover)) for k, f in (("indoor", g.indoor), ("terrain", g.terrain))}


def test_both_worlds_compile_and_the_rover_stays_whole_in_them():
    for make in (g.indoor, g.terrain):
        sim = make(fixtures.rover())
        sim.run_for(1.0)
        assert sim.finite() and abs(sim.snapshot()[0].roll) < 1.0


def test_motors_bodies_and_masses_are_identical(both):
    a, b = both["indoor"], both["terrain"]
    assert a["actuators"] and a["actuators"] == b["actuators"] and a["gear"] == b["gear"] and a["torque_limits"] == b["torque_limits"]
    assert a["bodies"] == b["bodies"] and len(a["bodies"]) >= 5


def test_the_compiled_mass_is_the_defined_mass(both):
    want = g.defined_mass(fixtures.rover())
    assert 30 < want < 80  # the CAD estimate, not the 4 kg placeholder of the original simulator
    for f in both.values():
        assert f["mass"] == pytest.approx(want, rel=0.01)


def test_sensors_sit_in_the_same_place(both):
    a, b = both["indoor"]["sites"], both["terrain"]["sites"]
    assert a.keys() == b.keys() and {"lidar", "probe"} <= a.keys()
    for k in a:
        assert a[k][0] == b[k][0] and np.linalg.norm(np.subtract(a[k][1], b[k][1])) <= 0.001


def test_another_rover_reaches_both_worlds_too_and_would_not_pass_for_this_one(both):
    heavy = dataclasses.replace(fixtures.rover(), chassis_mass_kg=60.0)
    masses = [g.rover_facts(f(heavy))["mass"] for f in (g.indoor, g.terrain)]
    assert masses[0] == masses[1] and abs(masses[0] - both["indoor"]["mass"]) > 10
