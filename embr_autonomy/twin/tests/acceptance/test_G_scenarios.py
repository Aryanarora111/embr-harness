"""Gate G_scenarios: a scenario changes the physics it names, repeats from its seed, and impossible ones are refused."""
import json

import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.api.scenarios import ScenarioStore  # noqa: E402
from embr_twin.api.models import ScenarioSpec  # noqa: E402
from embr_twin.checks.metrics import g_scenarios as g  # noqa: E402


def test_placed_rock_log_and_hot_spot_stand_where_they_were_put():
    t = g.placed_types()
    assert set(t) == {"rockfall", "log", "hotspot"} and all(v["present"] for v in t.values()), t


def test_every_forecast_scenario_changes_what_it_is_named_after():
    t = g.forecast_types()
    assert set(t) == set(g.CHANGES) and all(v["present"] for v in t.values()), t


def test_impossible_worlds_are_refused_with_a_reason():
    no = g.rejected()
    assert len(no) == len(g.BAD) and all(no.values()), no
    assert g.scenario(obstacles=[g.ROCK, g.LOG])  # and the possible ones are not


def test_a_start_on_an_obstacle_or_a_cliff_never_counts_as_an_attempt():
    from embr_twin.checks import fixtures
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None), dem=fixtures.dem_of(lambda x, y: 0.9 * x.clip(-30, 30) + 0.0 * y))
    env.reset(seed=0, options={"centre": (0.0, 0.0), "goal": (0.0, 10.0)})
    assert not env.start.valid and env.step((0.0, 0.0))[-1]["outcome"] == "invalid_start"


def test_the_seed_and_nothing_else_picks_the_world():
    assert g.reproducible() == {"same_seed_same_world": True, "other_seed_other_world": True}


def test_a_saved_scenario_never_changes(tmp_path):
    store = ScenarioStore(tmp_path)
    s = g.scenario(obstacles=[g.ROCK])
    spec = {k: v for k, v in s.model_dump().items() if k in ScenarioSpec.model_fields}
    one = store.create(ScenarioSpec(**spec))
    two = store.create(ScenarioSpec(**{**spec, "title": "Changed afterwards"}))
    assert (one.version, two.version) == (1, 2) and store.get(s.id, 1) == one != store.get(s.id)
    json.dumps(one.model_dump(), allow_nan=False)
