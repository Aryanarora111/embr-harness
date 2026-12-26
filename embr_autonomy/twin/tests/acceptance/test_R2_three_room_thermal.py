"""Gate R2_three_room_thermal: the rover team's rooms and controller, unchanged, still find the hot spot by its heat.

Needs the rooms of pull request 88; checks/rooms.py says how to get them. Without them nothing here passes.
"""
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import r2_three_room_thermal as g  # noqa: E402

if g.source() is None:
    pytest.skip("the three rooms are not in this simulator; see embr_twin/checks/rooms.py", allow_module_level=True)


@pytest.fixture(scope="module")
def runs():
    """Every room with two seeds."""
    return g.run_all([(room, seed) for room in g.ROOMS for seed in g.SEEDS])


@pytest.mark.parametrize("room", g.ROOMS)
def test_the_probe_reads_the_spot_and_the_rover_stands_by_it(runs, room):
    for r in (r for r in runs if r["room"] == room):
        assert g.found(r), r
        assert r["ticks_not_finite"] == 0 and r["decisions"] > 100


def test_a_room_gives_the_same_run_again_whatever_the_seed(runs):
    # If this ever fails, the rooms have got some chance in them, and runs with different seeds may be counted as trials.
    for a, b in zip(runs[::2], runs[1::2]):
        assert {**a, "seed": 0} == {**b, "seed": 0}


def test_decisions_follow_from_sensors_but_room_three_is_told_where_to_go(runs):
    assert sum(r["oracle_reads"] for r in runs) == 0
    # Rooms 1 and 2 are a search. Room 3 gets the way to the spot in its order, so it proves driving and probing, not finding.
    assert {r["room"] for r in runs if r["told_where_the_spot_is"]} == {3}


def test_a_run_that_only_stops_somewhere_does_not_count(runs):
    good = runs[0]
    for lie in ({"probe_max_c": 69.9}, {"distance_at_probe_max_m": 2.1}, {"state": "FAULT"}, {"spots_recorded": 0}):
        assert not g.found({**good, **lie})
