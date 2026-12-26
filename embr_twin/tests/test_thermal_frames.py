"""Frames of the real camera's kind take the place of the simulated heat reading, and never pass for cold ground."""
import math

import numpy as np
import pytest

from embr_twin.sensors import thermal_frames as tf
from embr_twin.tests.conftest import needs_sim

ANGLES = np.radians(np.linspace(-45, 45, 9))


def _frame(hot=None, at_deg=0.0, ambient=20.0, rows=120):
    """A synthetic frame in the camera's own coding, with a hot spot three degrees wide."""
    c = np.full((rows, 160), ambient)
    if hot is not None:
        c[50:70, np.abs(tf.column_angles() - math.radians(at_deg)) < math.radians(1.5)] = hot
    return np.round((c + 273.15) * 100).astype(np.uint16)


def test_a_hot_spot_lands_in_the_bin_of_its_direction_and_only_there():
    for k, a in enumerate(ANGLES):
        b = tf.bins(tf.celsius(_frame(80.0, math.degrees(a))), ANGLES)
        assert int(np.argmax(b)) == k and b[k] == pytest.approx(80.0, abs=0.01)
        assert np.delete(b, k) == pytest.approx(np.full(8, 20.0), abs=0.01)
    assert tf.column_angles()[0] > 0 > tf.column_angles()[-1]  # the left of the picture is the left of the rover


def test_the_camera_does_not_see_beyond_its_picture():
    b = tf.bins(tf.celsius(_frame()), np.radians([-60.0, 0.0, 60.0]))
    assert np.isnan(b[[0, 2]]).all() and b[1] == pytest.approx(20.0, abs=0.01)


def test_pictures_without_temperatures_are_refused():
    for bad in (np.zeros((120, 160, 3), np.uint8), np.full((120, 160), 8000, np.uint16), np.zeros((120, 160), np.uint16), np.full((60, 80), 29315, np.uint16)):
        with pytest.raises(ValueError):
            tf.celsius(bad)
    assert tf.celsius(_frame(rows=122)).shape == (120, 160)
    hole = _frame()
    hole[3, 3] = 0
    assert np.isnan(tf.celsius(hole)[3, 3]) and np.nanmin(tf.celsius(hole)) > 19


def test_a_recording_can_be_read_back(tmp_path):
    np.savez(tmp_path / "walk.npz", t=[0.0, 0.115], frames=np.stack([_frame(), _frame(60.0)]))
    t, f = tf.load(tmp_path / "walk.npz")
    assert t[1] == 0.115 and np.nanmax(tf.celsius(f[1])) == pytest.approx(60.0, abs=0.01)
    np.save(tmp_path / "one.npy", _frame())
    assert tf.load(tmp_path / "one.npy")[1].shape == (1, 120, 160)
    np.savez(tmp_path / "bad.npz", t=[1.0, 1.0], frames=np.stack([_frame(), _frame()]))
    with pytest.raises(ValueError, match="increasing"):
        tf.load(tmp_path / "bad.npz")


@needs_sim
def test_the_mission_opens_a_track_from_a_frame_and_learns_nothing_from_an_old_one():
    from embr_twin.mission.executive import MissionOrder, SearchMission
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(task="mission", scene_prior=None))
    env.reset(seed=3_000_000)
    v = env.view()
    for raw, age, looked, tracks in ((_frame(90.0), 0.1, True, 1), (_frame(90.0), 5.0, False, 0), (_frame(), 0.1, True, 0)):
        m = SearchMission(MissionOrder("frames", (-6.0, -6.0, 6.0, 6.0)))
        m.loc.start(v)
        m._sense(tf.into_view(v, raw, age))
        assert len(m.cands) == tracks and (m.coverage.fraction > 0) == looked
