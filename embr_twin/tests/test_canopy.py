"""Trees and buildings from lidar: a synthetic scene with known answers, then the committed site data."""
import numpy as np
import pytest

from embr_harness.reference.terrain_hfield import GridSpec
from embr_twin.geo.canopy import SiteObjects, detect
from embr_twin.geo.dem import DEM, zone_bounds
from embr_twin.scene.priors import ScenePrior


def _dem(h):
    return DEM(h, GridSpec(west_center_E=0.0, north_center_N=float(h.shape[0] - 1), dx=1.0, dy=1.0,
                           nrow=h.shape[0], ncol=h.shape[1]), {})


def test_finds_planted_trees_and_a_pitched_roof():
    pytest.importorskip("scipy")
    y, x = np.mgrid[0:120, 0:120].astype(float)
    ground = 0.2 * x + 0.1 * y  # an asymmetric slope, so a swapped axis or a flipped row would show
    top = np.zeros_like(x)
    trees = [(20, 30, 12.0), (50, 25, 18.0), (90, 100, 9.0), (30, 90, 22.0)]  # column, row, height
    for c, r, h in trees:
        top = np.maximum(top, h - 2.2 * np.hypot(x - c, y - r))
    crown = (top > 0) & (np.isin(top, [t[2] for t in trees], invert=True))
    top[crown] *= np.random.default_rng(0).uniform(0.75, 1.0, crown.sum())  # lidar crowns are ragged, roofs are not
    roof = (np.abs(x - 75) < 9) & (np.abs(y - 50) < 6)
    top[roof] = 6.0 - 0.3 * np.abs(y[roof] - 50)
    d = detect(_dem(ground + top), _dem(ground))
    got = sorted(zip(d["tree_E"], 119 - d["tree_N"], d["tree_h"]))
    assert len(got) == len(trees)
    assert np.allclose(got, sorted((float(c), float(r), h) for c, r, h in trees), atol=1.0)
    assert d["buildings"][50, 75] and not any(d["buildings"][r, c] for c, r, _ in trees)


def test_site_objects_and_zone():
    o = SiteObjects.load("quail_ridge_objects2018")
    w, s, e, n = zone_bounds("campus_to_quail_ridge")
    inside = (o.tree_E > w) & (o.tree_E < e) & (o.tree_N > s) & (o.tree_N < n)
    assert 20 < inside.sum() / ((e - w) * (n - s) / 1e4) < 150  # trees per hectare
    assert not o.building_near(327730.0, 5535280.0, 25.0)  # forest on the Pine Trail side
    assert o.building_near(327925.0, 5536215.0, 25.0)  # large building at Quail Ridge


def test_crop_keeps_heights_in_place():
    full, part = DEM.load(name="hrdem1m"), DEM.load(name="hrdem1m@campus_to_quail_ridge")
    assert part.bounds_EN() == pytest.approx(zone_bounds("campus_to_quail_ridge"))
    for E, N in ((327800.0, 5535300.5), (328100.25, 5536200.0)):
        assert part.height(E, N) == pytest.approx(full.height(E, N), abs=1e-9)


def test_mapped_trees_stand_where_the_lidar_saw_them():
    prior = ScenePrior.load("quail_ridge_corridor_v2")
    patch = DEM.load(name=prior.spec["terrain"]).patch(327730.0, 5535280.0)
    o = SiteObjects.load("quail_ridge_objects2018")
    mapped = o.trees_near(patch.centre_E, patch.centre_N, 39.0)
    a, b = (prior.sample(patch, np.random.default_rng(k)) for k in (1, 1))
    assert [(t.x, t.y) for t in a.trees] == [(t.x, t.y) for t in b.trees]
    near = [np.hypot(mapped[:, 0] - t.x, mapped[:, 1] - t.y).min() < 2.0 for t in a.trees]
    assert np.mean(near) > 0.65 and 0.6 < len(a.trees) / len(mapped) < 1.4
