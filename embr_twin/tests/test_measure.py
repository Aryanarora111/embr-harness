"""Measured values of the physical rover become one rover, one world and one study."""
import json

import numpy as np
import pytest

from embr_twin.rover import measure
from embr_twin.rover.budget import RoverBudget


@pytest.fixture(scope="module")
def sheet():
    return measure.template()


def _fill(sheet, **values):
    m = json.loads(json.dumps(sheet))
    for k, (v, u) in values.items():
        g, _, n = k.partition("__")
        m[g][n].update(measured=v, uncertainty=u)
    return m


def test_the_built_rover_has_the_measured_values(sheet):
    m = _fill(sheet, rover__mass_kg=(61.0, 0.3), rover__com_x_m=(0.02, 0.005), rover__com_height_m=(0.17, 0.01),
              rover__wheel_torque_nm=(9.0, 1.0), rover__battery_wh=(400.0, 10.0), drive__gear_ratio=(25.0, 0.0), parts__battery_cells=(2.3, 0.0))
    files = measure.build(m, "t_1")["files"]
    b = RoverBudget(next(v for p, v in files.items() if p.parent.name == "budgets"))
    f = b.nominal().facts
    assert [f[k] for k in ("mass_kg", "com_x_m", "com_height_m", "wheel_torque_nm", "battery_wh", "part_battery_cells_kg")] \
        == pytest.approx([61.0, 0.02, 0.17, 9.0, 400.0, 2.3], rel=1e-3)
    rng = np.random.default_rng(0)
    rows = [b.sample(rng).facts for _ in range(200)]
    assert all(60.7 <= r["mass_kg"] <= 61.3 and 8.0 <= r["wheel_torque_nm"] <= 10.0 for r in rows)
    loaded = b.sample(np.random.default_rng(0), extra_parts=[{"name": "payload", "shape": "box", "size_m": [0.3, 0.3, 0.2],
                      "at_m": [[0, 0, 0.3]], "mass_kg": {"dist": "fixed", "value": 10.0}, "position_sd_m": 0.0}])
    assert 70.7 <= loaded.facts["mass_kg"] <= 71.3  # a payload comes on top of the weighed rover


def test_what_is_not_measured_keeps_its_estimate(sheet):
    m = _fill(sheet, world__gnss_sigma_m=(1.5, 0.2))
    files = measure.build(m, "t_2")["files"]
    new = RoverBudget(next(v for p, v in files.items() if p.parent.name == "budgets"))
    assert new.nominal().facts == RoverBudget.load().nominal().facts
    prior = next(v for p, v in files.items() if p.parent.name == "priors")
    assert (prior["sensors"]["gnss_sigma_m"]["low"], prior["sensors"]["gnss_sigma_m"]["high"]) == pytest.approx((1.3, 1.7))


def test_studies_draw_the_measured_rover_and_ground(sheet, tmp_path, monkeypatch):
    from embr_twin.forecast import study
    from embr_twin.rover import budget

    m = _fill(sheet, rover__mass_kg=(61.0, 0.3), world__ground_friction=(0.55, 0.02))
    files = measure.build(m, "t_3")["files"]
    folder = tmp_path / "studies"
    folder.mkdir()
    for s in (measure.READINESS, measure.FORECAST):
        (folder / f"{s}.json").write_text((study.STUDIES / f"{s}.json").read_text())
    for p, v in files.items():
        if p.parent.name == "studies":
            (folder / p.name).write_text(json.dumps(v))
        if p.parent.name == "budgets":
            monkeypatch.setattr(budget, "BUDGETS", tmp_path)
            (tmp_path / p.name).write_text(json.dumps(v))
    for s in (measure.READINESS, measure.FORECAST):
        u = study.Study.load(folder / f"{s}_t_3.json").draw("nominal", 0)["unknowns"]
        assert 60.7 <= u["rover.mass_kg"] <= 61.3 and 0.53 <= u["ground.friction.mean"] <= 0.57


def test_the_report_says_what_training_covers(sheet):
    m = _fill(sheet, rover__mass_kg=(200.0, 1.0), rover__wheel_torque_nm=(12.0, 1.0), shape__wheelbase_m=(1.3, 0.01))
    v = {r["value"]: r["verdict"] for r in measure.build(m, "t_4")["report"]}
    assert v["rover.mass_kg"].startswith("OUTSIDE") and v["rover.wheel_torque_nm"].startswith("inside") and v["shape.wheelbase_m"].startswith("DIFFERS")


@pytest.mark.parametrize("values,why", [({}, "nothing is measured"), ({"rover__mass_kg": (50.0, None)}, "needs an uncertainty"),
                                        ({"rover__mass_kg": (5.0, 1.0)}, "rollers alone"), ({"rover__wheel_torque_nm": (40.0, 1.0)}, "gearbox rating"),
                                        ({"rover__mass_kg": (-1.0, 0.1)}, "above zero")])
def test_a_wrong_sheet_is_refused(sheet, values, why):
    with pytest.raises(ValueError, match=why):
        measure.build(_fill(sheet, **values), "t_5")
