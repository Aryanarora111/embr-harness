"""Gate G_corridor_visual: surveyed ground under the whole route from Upper Cascades to Quail Ridge, without steps between patches."""
import numpy as np
import pytest

from embr_twin.checks.metrics import g_corridor_visual as g
from embr_twin.eval.corridor import TERRAIN
from embr_twin.geo.dem import DEM


@pytest.fixture(scope="module")
def xy():
    return g.route()


@pytest.fixture(scope="module")
def dem():
    return DEM.load(name=TERRAIN)


def test_the_route_is_long_and_in_one_piece(xy):
    assert g.length(xy) >= 100 and np.linalg.norm(np.diff(xy, axis=0), axis=1).max() <= 1.0 + 1e-6


def test_every_metre_has_surveyed_ground_around_it(xy, dem):
    assert g.covered(xy, dem).mean() >= 0.99
    w, s, e, n = dem.bounds_EN()
    assert g.covered(np.array([[w + 10, (s + n) / 2], [(w + e) / 2, (s + n) / 2]]), dem).tolist() == [False, True]


def test_neighbouring_patches_meet_without_a_step(xy, dem):
    ps = g.patches(xy, dem)
    assert len(ps) > 3 and max(g.seam(a, b) for a, b in zip(ps, ps[1:])) <= 0.05


def test_a_patch_put_down_wrong_is_noticed(xy, dem):
    a, b = g.patches(xy, dem)[:2]
    b.H0 += 0.06  # six centimetres too high
    assert g.seam(a, b) > 0.05
    b.H0 -= 0.06
    b.heights_local = b.heights_local[:, ::-1]  # mirrored
    assert g.seam(a, b) > 0.05


def test_no_height_on_the_route_jumps(xy, dem):
    h = np.array([dem.height(*q) for q in xy])
    d = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    assert (np.abs(np.diff(h)) / np.maximum(d, 0.25)).max() < 1.0  # no metre of trail steeper than 45 degrees
