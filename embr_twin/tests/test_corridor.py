"""The drive along the whole trail: legs join up, and only a rover that stops getting ahead counts as needing help."""
import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim


def test_position_along_a_trail():
    from embr_twin.eval.corridor import _along, _at, _nearest

    xy = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]])
    s = _along(xy)
    assert s[-1] == 20.0 and _at(xy, s, 15.0) == pytest.approx([10.0, 5.0]) and _at(xy, s, 99.0) == pytest.approx([10.0, 10.0])
    assert _nearest(xy, s, np.array([12.0, 4.0]), 0.0, 20.0) == pytest.approx(14.0)
    assert _nearest(xy, s, np.array([12.0, 4.0]), 0.0, 6.0) == pytest.approx(6.0)  # never past the part looked at


@needs_sim
def test_first_legs_join_up():
    from embr_twin.eval.corridor import LEG_M, run_day

    r = run_day("nominal", 0, metres=1.2 * LEG_M)
    legs = r["legs"]
    assert r["helps"] == sum(q["outcome"] != "success" for q in legs) and len(legs) >= 2
    assert legs[0]["from_m"] == 0.0 and all(b["from_m"] > a["from_m"] for a, b in zip(legs, legs[1:]))
