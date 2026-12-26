"""Gate G_corridor_drive: the rover drives the trail, leg after leg, and nothing moves it but its wheels."""
import copy

import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import g_corridor_drive as g  # noqa: E402


@pytest.fixture(scope="module")
def day():
    return g.drive()


def test_three_legs_of_the_trail_are_driven(day):
    res, log = day
    assert g.moves(res, log)["driven"] >= 3 and all(q["finite"] for q in log)
    assert sum(q["outcome"] == "success" and q["path_m"] > 20 for q in res["legs"]) >= 3  # the last bit of the route is short


def test_every_leg_begins_where_the_last_one_ended(day):
    assert g.moves(*day)["teleports"] == 0


def test_the_result_says_that_it_was_driven_in_pieces(day):
    assert day[0]["drive"] == "segmented" and day[0]["helps"] == sum(q["outcome"] != "success" for q in day[0]["legs"])


def test_a_hidden_move_is_counted(day):
    res, log = day
    i = next(i for i, q in enumerate(res["legs"][:-1]) if q["outcome"] == "success")
    moved = copy.deepcopy(log)
    moved[i + 1]["first"] = (moved[i + 1]["first"][0] + 0.5, moved[i + 1]["first"][1])
    assert g.moves(res, moved)["teleports"] == 1
