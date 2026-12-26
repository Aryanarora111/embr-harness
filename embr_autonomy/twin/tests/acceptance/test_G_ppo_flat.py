"""Gate G_ppo_flat: PPO trained from several seeds drives to points on flat ground. Policies are released as ppo_flat_seed0, 1, 2 (checks/learned.py); without them nothing here passes."""
import pytest

pytest.importorskip("embr_local_sim")
pytest.importorskip("stable_baselines3")

from embr_twin.checks import learned  # noqa: E402
from embr_twin.checks.metrics import g_ppo_flat as g  # noqa: E402

if not learned.released(g.PREFIX):
    pytest.skip(f"no policy {g.PREFIX}<number> has been released", allow_module_level=True)


@pytest.fixture(scope="module")
def m():
    return g.measure()


def test_three_trainings_that_differ_in_their_seed(m):
    files = {learned.learned.sha256(p / "model.zip") for p in learned.released(g.PREFIX)}
    assert m["training_seeds"] >= 3 and len(files) >= 3


def test_every_one_of_them_reaches_the_goal(m):
    assert m["min_seed_success"] >= 0.9 and m["validation_episodes_per_seed"] >= 20


def test_they_decide_from_the_sensors_alone(m):
    assert m["oracle_obs_fields"] == 0


def test_the_physics_stayed_sound(m):
    assert m["nonfinite_count"] == 0
