"""Gate G_hybrid: learned driver and planner together are no worse than the planner alone, and safety is in neither of them."""
import pytest

pytest.importorskip("embr_local_sim")
pytest.importorskip("stable_baselines3")

from embr_twin.checks import learned  # noqa: E402
from embr_twin.checks.metrics import g_hybrid as g  # noqa: E402


@pytest.fixture(scope="module")
def m():
    if not learned.released(g.PREFIX):
        pytest.skip("no policy curriculum_<number> has been released")
    return g.measure()


def test_the_hybrid_is_no_worse_than_the_planner_on_the_same_worlds(m):
    assert m["hybrid_success_minus_classical"] >= 0


def test_every_change_to_the_planner_is_on_record(m):
    assert m["fallback_events_logged"]


def test_the_learned_part_really_drives(m):
    rows = m["details"]["hybrid"]["rows"]
    assert m["details"]["hybrid"]["oracle_reads"] == 0 and any(r["outcome"] == "success" for r in rows)


def test_a_reckless_driver_cannot_pass_the_supervisor():
    s = g.safety_holds()
    assert s["ok"], s
