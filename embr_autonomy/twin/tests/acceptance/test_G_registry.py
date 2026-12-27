"""Gate G_registry: every rover number has a source and an SI unit, and what nobody knows stays unknown."""
import copy
import json

import numpy as np
import pytest

from embr_twin.checks.metrics import g_registry as g
from embr_twin.rover.budget import RoverBudget

PARAMS = json.loads(g.REGISTRY.read_text())["parameters"]


def test_every_parameter_has_a_source_or_says_that_it_has_none():
    assert len(PARAMS) >= 40 and not [p["id"] for p in PARAMS if g.lacks_provenance(p)]
    p = next(p for p in PARAMS if p["source_kind"] == "MANUFACTURER_SPEC")
    assert g.lacks_provenance({**p, "source_ref": None}) and g.lacks_provenance({**p, "provenance_note": ""})


def test_values_are_the_original_numbers_in_si_units():
    assert not [p["id"] for p in PARAMS if g.breaks_units(p)]
    by = {p["id"]: p for p in PARAMS}
    assert by["motor.no_load_speed"]["value_si"] == pytest.approx(4860 * 2 * np.pi / 60)
    assert g.breaks_units({**by["motor.nominal_torque"], "value_si": 972.0})  # mN m left as they were
    assert g.breaks_units({**by["motor.mass"], "unit_si": "g"})


def test_nothing_unknown_or_unmeasured_is_passed_off_as_known():
    assert not [p["id"] for p in PARAMS if g.pretends_to_know(p)]
    unknown = next(p for p in PARAMS if p["id"] == "mass.total")
    assert g.pretends_to_know({**unknown, "value_si": 50.0})  # the estimate must not slip in here
    spec = next(p for p in PARAMS if p["id"] == "motor.nominal_torque")
    assert g.pretends_to_know({**spec, "calibration_status": "MEASURED"})


def test_every_rover_the_twin_builds_has_a_possible_inertia():
    found = g.tensors()
    assert len(found) > g.DRAWS and g.bad_tensors(found) == []
    name, (m, t) = next(iter(found.items()))
    wrong = copy.deepcopy(t)
    wrong[2, 2] = 3 * (t[0, 0] + t[1, 1])  # breaks the triangle rule of any real body
    assert g.bad_tensors({name: (m, wrong)}) == [name] and g.bad_tensors({name: (-1.0, t)}) == [name]


def test_the_simulated_drive_uses_the_registry_numbers():
    by, d = {p["id"]: p["value_si"] for p in PARAMS}, RoverBudget.load().spec["drivetrain"]
    assert d["motor_torque_nm"] == pytest.approx(by["motor.nominal_torque"]) and d["gear_ratio"] == pytest.approx(by["gear.ratio"])
    assert d["motor_speed_rad_s"] == pytest.approx(by["motor.nominal_speed"]) and d["gear_torque_limit_nm"] == pytest.approx(by["gear.cont_torque_limit"])
