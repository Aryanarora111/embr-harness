"""Probabilistic scenes: reproducible sampling, plausible statistics, real physics, honest sensing."""
import math

import numpy as np
import pytest

from embr_twin.geo.dem import DEM, Patch
from embr_twin.scene.priors import ScenePrior, correlated_field, draw
from embr_twin.tests.conftest import needs_sim


@pytest.fixture(scope="module")
def qr():
    d = DEM.load()
    return d.patch(*d.waypoint_EN("quail_ridge_est"))


def test_every_prior_parameter_says_how_to_estimate_it():
    for name in ScenePrior.names():
        spec = ScenePrior.load(name).spec
        assert spec["status"] in {"ASSUMED", "MEASURED", "MIXED"}
        for group in ("terrain_error", "trees", "rocks"):
            for key, p in spec[group].items():
                if key == "inventory":  # a data set with its own manifest, not a parameter
                    continue
                assert "dist" in p, (group, key)
                if p["dist"] != "fixed" and group != "logs":
                    assert "basis" in p, (group, key)


def test_sampling_is_reproducible_and_varies_by_seed(qr):
    pr = ScenePrior.load("quail_ridge_v0")
    a = pr.sample(qr, np.random.default_rng(5))
    b = pr.sample(qr, np.random.default_rng(5))
    c = pr.sample(qr, np.random.default_rng(6))
    assert a.summary() == b.summary()
    assert np.array_equal(a.truth.heights_local, b.truth.heights_local)
    assert a.summary() != c.summary()


def test_truth_differs_from_belief_by_the_sampled_error(qr):
    sc = ScenePrior.load("quail_ridge_v0").sample(qr, np.random.default_rng(1), objects=False)
    err = sc.truth.heights_local - sc.belief.heights_local
    assert err.std() == pytest.approx(sc.params["terrain_sigma_m"], rel=0.25)
    assert abs(sc.truth.height_local(0, 0)) < 1e-9  # start stays at z = 0
    assert sc.belief is qr  # the rover's map is untouched


def test_correlated_field_statistics():
    f = correlated_field((161, 161), 0.5, 1.0, 15.0, np.random.default_rng(0))
    assert f.std() == pytest.approx(1.0, rel=1e-6)
    # neighbouring cells are strongly correlated, far cells are not
    assert np.corrcoef(f[:, :-1].ravel(), f[:, 1:].ravel())[0, 1] > 0.95
    assert abs(np.corrcoef(f[:, :-60].ravel(), f[:, 60:].ravel())[0, 1]) < 0.5


def test_objects_respect_clear_zones_and_spacing(qr):
    pr = ScenePrior.load("quail_ridge_v0")
    goal = (15.0, 5.0)
    for s in range(5):
        sc = pr.sample(qr, np.random.default_rng(s), keep_clear=[goal])
        for t in sc.trees:
            assert math.hypot(t.x, t.y) >= 3.0 and math.hypot(t.x - goal[0], t.y - goal[1]) >= 3.0
        pts = np.array([[t.x, t.y] for t in sc.trees])
        if len(pts) > 1:
            d = np.linalg.norm(pts[:, None] - pts[None], axis=-1) + np.eye(len(pts)) * 99
            assert d.min() >= 2.5 - 1e-9
        assert all(r.mass > 0 for r in sc.rocks)


def test_tree_density_tracks_the_prior(qr):
    pr = ScenePrior.load("quail_ridge_v0")
    ratios = []
    for s in range(30):
        sc = pr.sample(qr, np.random.default_rng(s), objects=True, terrain_error=False)
        ratios.append(len(sc.trees) / (sc.params["tree_density_per_ha"] * 0.64))
    # aspect thinning and spacing remove some; most of the Poisson intensity survives
    assert 0.3 < np.median(ratios) < 1.3


def test_draw_kinds():
    rng = np.random.default_rng(0)
    assert draw({"dist": "fixed", "value": 2.0}, rng) == 2.0
    v = draw({"dist": "lognormal", "median": 1.0, "sigma": 0.5, "min": 0.5, "max": 2.0}, rng, size=1000)
    assert v.min() >= 0.5 and v.max() <= 2.0 and 0.8 < np.median(v) < 1.2


# --- physics -------------------------------------------------------------------------------
def _flat(n=161, half=40.0):
    return Patch(np.zeros((n, n)), 2 * half / (n - 1), half, 0.0, 0.0, 0.0)


@needs_sim
def test_tree_blocks_rover_and_lidar_sees_it_but_not_ground():
    from embr_local_sim.types import DriveCommand

    from embr_twin.scene.mjcf import scene_xml
    from embr_twin.scene.priors import SceneSample, Tree
    from embr_twin.sim.terrain_sim import TerrainSim

    flat = _flat()
    sc = SceneSample(belief=flat, truth=flat, trees=[Tree(4.0, 0.0, 0.0, 0.4, 20.0)])
    t = TerrainSim(flat, objects_xml=scene_xml(sc))
    t.reset(0, 0, 0)
    sens = t.sim.snapshot()[1]
    mid = len(sens.lidar_ranges) // 2
    assert sens.lidar_ranges[mid] < 4.0  # sees the trunk ahead
    assert max(sens.lidar_ranges) == pytest.approx(sens.lidar_max_range)  # ground is not an obstacle
    gt = t.sim.run_for(25.0, DriveCommand(t.params.max_vx, 0.0, 0.0, "test"))
    assert gt.root_pos[0] < 4.0 - 0.2  # did not pass through the tree
    assert any(n.startswith("obs_tree") for n in t.obstacle_contacts())


@needs_sim
def test_small_rock_is_a_free_body_that_moves_when_pushed():
    from embr_local_sim.types import DriveCommand

    from embr_twin.scene.mjcf import scene_xml
    from embr_twin.scene.priors import Rock, SceneSample
    from embr_twin.sim.terrain_sim import TerrainSim

    flat = _flat()
    r = 0.08
    rock = Rock(1.2, 0.0, r * 0.7 + 0.01, r, r, r * 0.7, 0.0, True, 2650 * 4 / 3 * math.pi * r * r * r * 0.7, 0.6)
    sc = SceneSample(belief=flat, truth=flat, rocks=[rock])
    t = TerrainSim(flat, objects_xml=scene_xml(sc, goal=(10.0, 0.0)))
    assert t.is_free("obs_rock0")
    t.reset(0, 0, 0)
    bid = int(t.sim.model.geom_bodyid[t.sim.model.geom("obs_rock0").id])
    start = t.sim.data.xpos[bid].copy()
    t.sim.run_for(12.0, DriveCommand(t.params.max_vx, 0.0, 0.0, "test"))
    moved = np.linalg.norm(t.sim.data.xpos[bid][:2] - start[:2])
    assert moved > 0.05 and t.sim.finite()


@needs_sim
def test_env_runs_on_sampled_world_with_lidar_in_obs():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(max_episode_s=3.0))
    obs, info = env.reset(seed=3)
    assert info["scene"]["n_trees"] >= 0 and obs.shape == (77,)
    lid = obs[env.obs_layout["lidar"]]
    assert np.all((lid > 0) & (lid <= 1.0 + 1e-6))
    # the heightmap comes from the belief DEM, not the true ground
    assert env.belief is not env._tsim.patch


def _worlds(name, seed=5, sigma_deg=0.0):
    d = DEM.load()
    p = d.patch(*d.waypoint_EN("quail_ridge_est"), half_size=40.0, spacing=0.5)
    return ScenePrior.load(name).sample(p, np.random.default_rng(seed), keep_clear=[(10.0, 5.0)])


def test_v1_keeps_the_objects_of_v0_and_changes_only_their_support():
    a, b = _worlds("quail_ridge_v0"), _worlds("quail_ridge_v1")
    assert np.array_equal(a.truth.heights_local, b.truth.heights_local)
    assert [(r.x, r.y, r.rx, r.mass) for r in a.rocks] == [(r.x, r.y, r.rx, r.mass) for r in b.rocks]
    assert [(g.x, g.y, g.length, g.yaw) for g in a.logs] == [(g.x, g.y, g.length, g.yaw) for g in b.logs]
    loose = [i for i, (r, q) in enumerate(zip(a.rocks, b.rocks)) if r.free and not q.free]
    assert loose == [r["rock"] for r in b.reclassified] and not a.reclassified  # every change is on record
    assert all(r["slope_deg"] >= 10.0 for r in b.reclassified)


def test_v1_objects_rest_on_the_true_ground():
    s = _worlds("quail_ridge_v1")
    h = s.truth.height_local
    assert s.logs and s.rocks
    for g in s.logs:
        gaps = [g.z0 + (g.z1 - g.z0) * (t + 0.5) - 0.6 * g.radius
                - h(g.x + t * g.length * np.cos(g.yaw), g.y + t * g.length * np.sin(g.yaw)) for t in np.linspace(-0.5, 0.5, 9)]
        assert min(gaps) == pytest.approx(0.0, abs=1e-6)  # touches, never sinks past its bedding
    for r in s.rocks:
        assert r.z - r.rz < h(r.x, r.y)  # the anchored height is always partly in the ground


@needs_sim
def test_visuals_match_physics_on_a_sampled_world():
    """Drawn ground, trees, logs and rocks are where the physics has them, and nothing floats or is sunk."""
    from embr_twin.checks.visual_physics import check_world

    assert [k for k, ok in check_world(3)["checks"].items() if not ok] == []
