"""Recognising ground by its slope, and pricing position fixes whose errors last."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from embr_twin.geo.dem import Patch
from embr_twin.mission.ground import GroundMemory, felt_slope, map_slope
from embr_twin.mission.localizer import FixQuality, Localizer
from embr_twin.scene.priors import correlated_field
from embr_twin.sensors.gnss import DRIFT_SHARE, GnssFix, GnssReceiver
from embr_twin.sim.reset import _slope_quat


def patch(h, half=20.0):
    return Patch(h, 2 * half / (h.shape[0] - 1), half, 0.0, 0.0, 0.0)


def world(seed=0, sigma=0.12):
    """What the rover was told (a gentle plane) and what is really there."""
    x = np.linspace(-20, 20, 81)
    told = 0.05 * x[None, :] + 0.02 * -x[:, None]
    return patch(told), patch(told + correlated_field(told.shape, 0.5, sigma, 3.0, np.random.default_rng(seed)))


def view(truth, told, x, y, yaw, rng, noise=math.radians(0.3)):
    gx, gy = map_slope(truth, x, y, yaw)
    n = np.array([-gx, -gy, 1.0]) / math.sqrt(1 + gx * gx + gy * gy)
    c, s = math.cos(yaw), math.sin(yaw)
    roll = math.asin(-(-s * n[0] + c * n[1]))
    pitch = math.atan2(c * n[0] + s * n[1], n[2])
    return SimpleNamespace(roll=roll + rng.normal(0, noise), pitch=pitch + rng.normal(0, noise), yaw=yaw, prior_map=told)


@pytest.mark.parametrize("yaw", [0.0, 1.0, -2.5])
def test_felt_slope_is_the_slope_of_the_ground(yaw):
    from embr_twin.sensors.frames import roll_pitch

    roll, pitch = roll_pitch(_slope_quat(yaw, 0.12, -0.2))
    assert felt_slope(roll, pitch, yaw) == pytest.approx((0.12, -0.2), abs=1e-6)
    x = np.linspace(-20, 20, 81)
    assert map_slope(patch(0.12 * x[None, :] + 0.2 * x[:, None]), 1.0, 2.0, yaw) == pytest.approx([0.12, -0.2], abs=1e-9)


def come_back(seed, off, lane=0.0):
    """Drive 4 m out with a known position, come back over the same ground believing to be `off` beside it."""
    told, truth = world(seed)
    g, rng = GroundMemory(), np.random.default_rng(seed)
    for x in np.arange(0.0, 4.0, 0.21):
        if g.feel(view(truth, told, x, 0.0, 0.0, rng), (x, 0.0), 0.0):
            g.remember(told, (x, 0.0), 0.0, (x, 0.0), 0.15)
    g.new = []
    for x in np.arange(3.8, 0.2, -0.21):
        if g.feel(view(truth, told, x, lane, math.pi, rng), (x, lane), 0.0):
            break
    return np.array([x, lane]), g.locate(told, (x, lane), 0.0, (x + off[0], lane + off[1]), 0.7 ** 2 * np.eye(2))


def test_comes_back_to_known_ground():
    before, after, sure = [], [], []
    for seed in range(12):
        off = 0.6 * np.array([math.cos(seed), math.sin(seed)])
        at, (xy, cov) = come_back(seed, off)
        before.append(np.hypot(*off))
        after.append(np.hypot(*(xy - at)))
        sure.append(math.sqrt(np.trace(cov) / 2))
    assert np.median(after) < 0.6 * np.median(before)
    assert np.sqrt(np.mean(np.square(after)) / 2) < 1.5 * np.mean(sure)  # as good as it says
    assert min(sure) >= 0.15 - 1e-9  # never better known than the ground it was compared with


def test_unknown_ground_says_nothing():
    told, truth = world()
    g, rng = GroundMemory(), np.random.default_rng(0)
    for x in np.arange(0.0, 3.6, 0.21):
        g.feel(view(truth, told, x, 0.0, 0.0, rng), (x, 0.0), 0.0)
    assert g.locate(told, (1.8, 0.0), 0.0, (1.8, 0.0), 0.25 * np.eye(2)) is None
    g.remember(told, (1.8, 0.0), 0.0, (1.8, 0.0), 0.5)
    g.new = [(x, 0.0, 0.0, 0.0, 0.0, 0.0) for x in np.arange(0.0, 3.6, 0.21)]
    assert g.locate(told, (1.8, 0.0), 0.0, (1.8, 0.0), 0.25 * np.eye(2)) is None  # as badly known as the rover itself


def fixes(drift_s, n=600, sigma=4.0):
    r = GnssReceiver(sigma, rng=np.random.default_rng(1), drift_s=drift_s)
    return [r.sample(float(t), (0.0, 0.0)) for t in range(1, n + 1)]


def test_receiver_errors_can_last():
    white, slow = np.array([(f.x, f.y) for f in fixes(0.0, 4000)]), np.array([(f.x, f.y) for f in fixes(100.0, 4000)])
    assert white.std() == pytest.approx(4.0, rel=0.05) and slow.std() == pytest.approx(4.0, rel=0.25)
    ratio = np.mean((slow[1:] - slow[:-1]) ** 2) / (2 * 16.0)
    assert ratio == pytest.approx(1 - DRIFT_SHARE * math.exp(-0.01), rel=0.1)


def test_lasting_errors_are_noticed():
    for drift, low, high in ((0.0, 0.0, 0.2), (100.0, 0.7, 0.98)):
        q = FixQuality()
        for f in fixes(drift):
            q.learn(f, (0.0, 0.0))
        assert low <= q.share <= high
    assert 30.0 < q.tau < 300.0


def test_standing_still_does_not_make_a_lasting_error_look_exact():
    told, _ = world()
    v = dict(yaw=0.0, roll=0.0, pitch=0.0, odom_x=0.0, odom_y=0.0, probe_state="STOWED", prior_map=told)
    from dataclasses import make_dataclass

    V = make_dataclass("V", ["t", "x", "y", "pose_sigma_m", "gnss_fix", *v])
    for drift, limit in ((0.0, 0.6), (200.0, None)):
        loc = Localizer()
        loc.update(V(0.0, 0.0, 0.0, 1.0, None, **v), 0.0)
        for f in fixes(drift, 600):
            out = loc.update(V(f.t, 0.0, 0.0, 1.0, f, **v), 0.0)
        assert math.hypot(out.x, out.y) < 3.0 * math.sqrt(2) * out.pose_sigma_m
        assert limit is None or out.pose_sigma_m < limit
        assert limit is not None or out.pose_sigma_m > 0.6


def test_the_same_ground_again_is_not_new_proof():
    """A look at known ground repeats its own error, so ten looks must not make the rover ten times as certain."""
    loc = Localizer()
    loc.start(SimpleNamespace(t=0.0, x=0.0, y=0.0, pose_sigma_m=1.0, odom_x=0.0, odom_y=0.0, gnss_fix=None))
    off, one = np.array([0.4, -0.5]), 0.6  # every look is wrong by the same, and says it is good to 0.6 m

    def look():
        P = np.linalg.inv(np.linalg.inv(loc.P[:2, :2]) + np.eye(2) / one ** 2)
        loc._settle(*loc._unheard(P @ (np.linalg.solve(loc.P[:2, :2], loc.s[:2]) + off / one ** 2), P))

    look()
    first = loc.sigma_m
    assert first == pytest.approx(1.0 / math.sqrt(1.0 + 1.0 / one ** 2), rel=1e-6)  # the first look counts in full
    for _ in range(10):
        look()
    assert 0.6 * first < loc.sigma_m < first  # independent looks would bring it to a third
    settled = loc.sigma_m
    loc._blur(1.0)
    look()
    assert loc.sigma_m < 1.05 * one  # after driving on, a look renews the position
    assert loc.sigma_m > 0.9 * settled
