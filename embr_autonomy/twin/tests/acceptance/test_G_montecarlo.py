"""Gate G_montecarlo: the engine counts right, repeats exactly, stops when told and never hides a crash."""
import json

import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import g_montecarlo as g  # noqa: E402
from embr_twin.forecast import runner  # noqa: E402
from embr_twin.forecast.study import Study  # noqa: E402

STUDY = Study.load(g.STUDY)


@pytest.fixture(scope="module")
def campaign(tmp_path_factory):
    """One drive of every scenario, stopped after the first result and then continued."""
    out = tmp_path_factory.mktemp("campaign")
    first = list(runner.run(STUDY, out, draws=1, episodes=1, workers=4, stop_after_s=0.001))
    kept = runner.read_rows(out)
    list(runner.run(STUDY, out, draws=1, episodes=1, workers=4))
    return out, first, kept, runner.read_rows(out)


def test_a_stopped_campaign_keeps_its_results_and_goes_on_without_repeating(campaign):
    out, first, kept, rows = campaign
    assert 1 <= len(first) == len(kept) < len(STUDY.scenarios) == len(rows)
    assert all(r in rows for r in kept) and len((out / "episodes.jsonl").read_text().splitlines()) == len(rows)


def test_a_case_run_again_is_the_same_to_the_last_bit(campaign, monkeypatch):
    rows = campaign[3]
    monkeypatch.setattr(g, "REPEATED", 4)
    assert g.differences_on_rerun(rows, STUDY) == 0
    changed = [{**r, "path_m": r.get("path_m", 0.0) + 1e-9} for r in rows]
    assert g.differences_on_rerun(changed, STUDY) == 4  # and a difference in the ninth decimal is seen


def test_every_reported_number_follows_from_the_episode_file(campaign, tmp_path):
    out, *_, rows = campaign
    assert g.unsupported_numbers(out / "episodes.jsonl", rows) == 0
    forged = [{**r, "outcome": "success"} for r in rows]
    f = tmp_path / "episodes.jsonl"
    f.write_text("".join(json.dumps({**r, "outcome": "timeout"}) + "\n" for r in rows))
    assert g.unsupported_numbers(f, forged) >= len(STUDY.scenarios)


def test_intervals_match_their_definition(campaign):
    assert g.wilson_error(campaign[3]) <= 1e-9
    lo, hi = g.wilson_by_roots(8, 10)
    assert (lo, hi) == (pytest.approx(0.4901625, abs=1e-6), pytest.approx(0.9433178, abs=1e-6))  # Wilson 1927, no continuity correction


def test_an_episode_that_crashes_is_shown_and_not_counted_as_the_rovers_failure():
    b = g.broken_episode(STUDY)
    assert b == {"outcome": "sim_error", "says_why": True, "void": 1, "counted": 3, "success_count": 3}


def test_different_seeds_give_different_worlds(campaign):
    rows = campaign[3]
    assert len({STUDY.seed(k, j) for k in range(50) for j in range(5)}) == 250
    other = runner._run_case({"study": STUDY.spec, "task": "drive", "policy": "planner", "scenario": "nominal", "draw": 1, "episode": 0})
    mine = next(r for r in rows if r["scenario"] == "nominal")
    assert other["place"] != mine["place"] and other["unknowns"] != mine["unknowns"]


def test_cancelling_from_the_dashboard_stops_the_work_and_keeps_what_was_done():
    c = g.cancel()
    assert c["state"] == "cancelled" and 1 <= c["finished"] < c["requested"] and not c["went_on_after"] and c["rate_uses_finished_only"], c
