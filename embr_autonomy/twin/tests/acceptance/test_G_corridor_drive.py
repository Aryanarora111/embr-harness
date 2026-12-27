"""Gate G_corridor_drive: the rover drives the trail, leg after leg, and nothing moves it but its wheels."""
import copy

import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import g_corridor_drive as g  # noqa: E402


@pytest.fixture(scope="module")
def day():
    return g.drive()


def test_three_patches_of_the_trail_are_driven(day):
    res, log = day
    assert g.moves(res, log)["driven"] >= 3 and all(q["finite"] for q in log)
    assert sum(q["outcome"] == "success" and q["path_m"] > 15 for q in res["legs"]) >= 3  # the last bit is short


def test_the_rover_stands_on_the_next_patch_where_it_stood_on_the_last(day):
    assert g.moves(*day)["teleports"] == 0


def test_the_result_says_how_it_was_driven_and_that_is_true(day):
    res, log = day
    assert res["drive"] in ("continuous", "segmented") and g.honest(res, log), g.world_kept(log)
    assert res["helps"] == sum(q["outcome"] != "success" for q in res["legs"])


def test_a_hidden_move_is_counted(day):
    res, log = day
    moved = copy.deepcopy(log)
    moved[-1]["first"] = (moved[-1]["first"][0] + 0.5, moved[-1]["first"][1])
    assert g.moves(res, moved)["teleports"] == 1


def test_a_world_drawn_anew_is_not_continuous(day):
    res, log = day
    other = copy.deepcopy(log)
    k = next(iter(other[0]["standing"].keys() & other[1]["standing"].keys()))
    other[1]["standing"][k] = (0.0, 0.0)
    assert not g.honest({**res, "drive": "continuous"}, other) and g.honest({**res, "drive": "segmented"}, other)
    for q in other:
        q["standing"] = {}  # nothing in common, as when every patch gets its own rocks and logs
    assert not g.honest({**res, "drive": "continuous"}, other) and not g.honest({**res, "drive": None}, log)
