"""Gate G_rl_curriculum: one policy good on flat ground, slopes, the real ground and the real world with everything on it.

Policies are released as curriculum_1, 2, ... (checks/learned.py); without them nothing here passes.
"""
import pytest

pytest.importorskip("embr_local_sim")
pytest.importorskip("stable_baselines3")

from embr_twin.checks import learned  # noqa: E402
from embr_twin.checks.metrics import g_rl_curriculum as g  # noqa: E402

if not learned.released(g.PREFIX):
    pytest.skip("no policy curriculum_<number> has been released", allow_module_level=True)


@pytest.fixture(scope="module")
def m():
    return g.measure()


def test_the_last_policy_passes_every_level(m):
    assert m["min_level_success"] >= 0.8


def test_the_real_ground_is_among_them(m):
    assert m["real_patch_level_passed"]


def test_nothing_learned_earlier_was_forgotten(m):
    assert m["regression_on_easier_levels"] == 0


def test_it_decides_from_the_sensors_alone(m):
    assert not any(r["oracle_reads"] or r["nonfinite"] for r in m["details"]["results"])
