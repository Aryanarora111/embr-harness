"""Position filter of the search mission, on synthetic motion where the truth is known by construction."""
import math
from dataclasses import dataclass

import numpy as np
import pytest

from embr_twin.mission.localizer import SLIDE, Localizer
from embr_twin.sensors.gnss import GnssFix


@dataclass(frozen=True)
class V:  # the part of a MissionView the filter reads
    t: float = 0.0
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    pose_sigma_m: float = 0.1
    odom_x: float = 0.0
    odom_y: float = 0.0
    roll: float = 0.0
    pitch: float = 0.0
    gnss_fix: object = None
    probe_state: str = "STOWED"
    prior_map: object = None  # no map: the ground is not recognised, the filter works from fixes alone


def seen_at_work(loc, sigma):
    """The run so far has shown that this receiver's errors are new every time. Until then the filter assumes that most of
    the error lasts for a minute, and rightly learns less from many fixes at one place."""
    rng = np.random.default_rng(99)
    for i in range(-200, 0):
        loc.quality.learn(GnssFix(float(i), *rng.normal(0, sigma, 2), sigma), (0.0, 0.0))


def drive(loc, legs, sigma=1.0, seed=0, slide=1.5, pitch=-0.15):
    """legs: (seconds, forward speed, turn command). The truth slides downhill (backwards, nose up) while
    turning, and the wheels do not notice. Returns the errors and the last view."""
    rng, t, yaw, true, odo, fix, err = np.random.default_rng(seed), 0.0, 0.0, np.zeros(2), np.zeros(2), None, []
    loc.update(V(pitch=pitch), 0.0)
    for secs, vx, wz in legs:
        for _ in range(int(round(secs / 0.2))):
            t += 0.2
            yaw += 0.4 * wz * 0.2
            h = np.array([math.cos(yaw), math.sin(yaw)])
            odo = odo + 0.2 * vx * h
            true = true + 0.2 * vx * h
            if wz:
                true = true + 0.2 * slide * SLIDE[0] * math.sin(pitch) / math.hypot(math.sin(pitch), 0.034) * h
            if abs(t - round(t)) < 1e-6:
                fix = GnssFix(t, *(true + rng.normal(0, sigma, 2)), sigma)
            v = loc.update(V(t=t, yaw=yaw, odom_x=odo[0], odom_y=odo[1], pitch=pitch, gnss_fix=fix), wz)
            err.append(math.hypot(v.x - true[0], v.y - true[1]))
    return np.array(err), v, true, odo


LEGS = [(10, 0.3, 0.0), (8, 0.0, 0.45), (10, 0.3, 0.0), (8, 0.0, -0.45)] * 4


def test_dead_reckoning_knows_about_the_slide():
    e, v, true, odo = drive(Localizer(), LEGS)
    wheels = math.hypot(*(odo - true))
    assert wheels > 5.0  # what wheels and gyro alone would have made of it
    assert math.hypot(v.odom_x - true[0], v.odom_y - true[1]) < 0.4 * wheels
    assert np.median(e) < 0.45


def test_slide_strength_is_learned_from_the_fixes():
    a, b = Localizer(), Localizer()
    drive(a, LEGS * 3, sigma=0.3, slide=2.0)
    drive(b, LEGS * 3, sigma=0.3, slide=0.0)
    assert a.s[2] > 1.4 * SLIDE[0] and b.s[2] < 0.4 * SLIDE[0]


def test_averaging_survives_driving_straight():
    """Straight driving is measured well by the wheels, so fixes keep averaging. Turning is not."""
    loc, other = Localizer(), Localizer()
    for q in (loc, other):
        q.update(V(), 0.0)
        seen_at_work(q, 1.0)
    _, v, *_ = drive(loc, [(60, 0.0, 0.0), (20, 0.3, 0.0)], sigma=1.0)
    assert v.pose_sigma_m < 0.25
    _, w, *_ = drive(other, [(60, 0.0, 0.0), (20, 0.0, 0.45)], sigma=1.0)
    assert w.pose_sigma_m > 1.5 * v.pose_sigma_m


def test_reported_sigma_matches_the_error():
    z = []
    for seed in range(12):
        loc = Localizer()
        e, v, *_ = drive(loc, LEGS, seed=seed)
        z.append(e[-1] / v.pose_sigma_m)
    assert 0.6 < math.sqrt(np.mean(np.square(z)) / 2) < 1.4


def test_later_fixes_also_move_a_spot_seen_earlier():
    loc = Localizer()
    loc.update(V(pose_sigma_m=1.0), 0.0)
    seen_at_work(loc, 1.0)
    loc.observe(7, (2.0, 0.0), 0.2)
    before = loc.spot_sigma(7)
    for i in range(1, 60):  # the rover really is at (1, 0)
        loc.update(V(t=float(i), gnss_fix=GnssFix(float(i), 1.0, 0.0, 1.0)), 0.0)
    assert loc.where(7)[0] == pytest.approx(3.0, abs=0.1) and loc.spot_sigma(7) < 0.4 * before
    assert loc.spread(7) == pytest.approx(0.2, abs=0.02)  # relative to the rover nothing was learned


def _two_looks(second):
    loc = Localizer()
    loc.update(V(), 0.0)
    loc.observe(1, (2.0, 0.0), 0.2)
    for i in range(1, 41):  # turning on a slope without a single fix
        loc.update(V(t=0.2 * i, pitch=-0.15), 0.45)
    loc.observe(2, second, 0.2)
    return loc


def test_seeing_a_listed_spot_again_corrects_the_rover():
    loc = _two_looks((3.0, 0.5))
    x, sig = loc.s[:2].copy(), loc.sigma_m
    assert loc.join(1, 2) and loc.tracks == [1]
    assert loc.sigma_m < 0.7 * sig
    want = np.array(loc.where(1)) - (3.0, 0.5)
    assert np.hypot(*(loc.s[:2] - want)) < 0.3 * np.hypot(*(x - want))


def test_an_unlikely_pairing_does_not_move_the_rover():
    loc = _two_looks((9.0, 0.0))
    x = loc.s[:2].copy()
    assert not loc.join(1, 2) and loc.tracks == [1]
    assert np.allclose(loc.s[:2], x)


def test_a_gap_in_control_widens_sigma():
    loc = Localizer()
    loc.update(V(), 0.0)
    assert loc.update(V(t=20.0, odom_x=3.0), 0.0).pose_sigma_m > 0.9


def test_unmodelled_motion_is_noticed():
    """Wheels report a drive that did not happen (spinning on a rock): the fixes win within 15 s."""
    loc, rng = Localizer(), np.random.default_rng(1)
    loc.update(V(), 0.0)
    seen_at_work(loc, 0.5)
    for i in range(1, 101):
        t = 0.2 * i
        fix = GnssFix(float(int(t)), *rng.normal(0, 0.5, 2), 0.5) if t >= 1 else None
        v = loc.update(V(t=t, odom_x=min(4.0, 0.35 * t), gnss_fix=fix), 0.0)
    assert math.hypot(v.x, v.y) < 1.0
