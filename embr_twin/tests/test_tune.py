"""Tuning the planner's settings: the statistics find a real effect, and settings survive the trip through a file."""
import json
from dataclasses import asdict, replace

import numpy as np
import pytest

from embr_twin.autonomy.planner import LocalPlanner, PlannerSettings
from embr_twin.rl import tune


def test_every_tuned_setting_exists_and_starts_inside_its_limits():
    base = asdict(PlannerSettings())
    assert set(tune.NAMES) == set(tune.LIMITS) == set(base) - {"shuttle_below"}
    for n in tune.NAMES:
        lo, hi = tune.LIMITS[n]
        assert lo <= base[n] - tune.STEP[n] and base[n] + tune.STEP[n] <= hi, n


def test_effects_finds_the_setting_that_matters_and_not_the_others():
    rng = np.random.default_rng(0)
    z = rng.choice([-1.0, 1.0], (400, len(tune.NAMES)))
    true = np.zeros(len(tune.NAMES))
    true[3] = 0.06
    gain, se = tune.effects(2 * z @ true + rng.normal(0, 0.45, 400), z)
    assert gain[3] == pytest.approx(0.06, abs=3 * se[3]) and gain[3] / se[3] > 2.5
    assert (np.abs(np.delete(gain / se, 3)) < 3.5).all()


def test_moved_keeps_the_limits():
    s = tune.moved(PlannerSettings(), np.full(len(tune.NAMES), 100.0))
    assert all(getattr(s, n) == tune.LIMITS[n][1] for n in tune.NAMES)


def test_arriving_always_beats_not_arriving():
    place = {"leg_m": 20.0}
    slow = tune.score({"outcome": "success", "time_s": 150.0, "left_m": 0.9, "place": place})
    close = tune.score({"outcome": "no_progress", "time_s": 150.0, "left_m": 1.0, "place": place})
    assert 0 < close < slow < tune.score({"outcome": "success", "time_s": 50.0, "left_m": 0.9, "place": place})


def test_a_settings_file_reaches_the_planner(tmp_path):
    pytest.importorskip("embr_local_sim")
    from embr_twin.forecast.runner import policy_hash
    from embr_twin.rl.evaluate import load_policy

    want = replace(PlannerSettings(), turn_rate=0.6)
    spec = tune._save(tmp_path / "s.json", want)
    assert load_policy(spec).settings == want and load_policy("planner").settings == PlannerSettings()
    assert policy_hash(spec) and policy_hash("planner") is None
    (tmp_path / "s.json").write_text(json.dumps({"settings": {"no_such_setting": 1}}))
    with pytest.raises(TypeError):
        load_policy(spec)


def test_compare_counts_pairs():
    r = tune.compare([True, False, False, True], [True, True, True, False])
    assert (r["planner"], r["tuned"], r["won"], r["lost"], r["gain"]) == (2, 3, 2, 1, 0.25)


def test_the_planner_uses_its_settings():
    assert LocalPlanner().settings.clearance_m == 0.62


def test_shuttle_turn_starts_only_after_both_sides_failed_and_stays_switchable():
    from dataclasses import dataclass

    @dataclass
    class View:
        t: float
        odom_total_m: float = 0.0
        yaw: float = 0.0
        x: float = 0.0
        y: float = 0.0
        max_wz: float = 0.8
        safety_reason: str | None = None

    def drive(settings):
        p, odo, asked = LocalPlanner(settings=settings), 0.0, []
        for k in range(150):  # a rover that rolls but does not come round
            vx, wz = p.turn(View(0.2 * k, odo), 1.0)
            odo += abs(vx) * 0.05
            asked.append((vx, wz))
        return asked

    assert all(vx == 0.0 for vx, _ in drive(PlannerSettings()))
    asked = drive(replace(PlannerSettings(), shuttle_below=0.06))
    first = next(k for k, a in enumerate(asked) if a[0] != 0.0)
    before = {np.sign(wz) for _, wz in asked[:first]}
    assert before == {1.0, -1.0} and asked[first][0] == 1.0  # forward first: only ground just driven may be reversed over
    legs = [a[0] for a in asked[first:]]
    assert {1.0, -1.0} == set(legs) and {wz for _, wz in asked[first:]} == {1.0}
