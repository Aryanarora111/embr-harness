"""Command handling regressions (audit P0-03/P0-04), rebuilt from the audit's description.

Before the fix: a manual command came back after e-stop release and after a reset, the runner kept
turning after the goal, and a lidar dropout was turned into 21 clear rays while the rover drove on.
"""
import json
import math
import urllib.error
import urllib.request

import numpy as np
import pytest

from embr_twin.control.authority import CommandAuthority, CommandRefused
from embr_twin.tests.conftest import needs_sim


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def drive():
    return 0.7, -0.2


@pytest.fixture
def ctl():
    c = CommandAuthority(clock=Clock())
    c.set_mode("manual")
    return c


def test_starts_in_hold_and_never_asks_autonomy():
    def forbidden():
        raise AssertionError("autonomy was asked without authority")

    c = CommandAuthority()
    assert c.decide(0.0, forbidden).source == "hold"
    c.set_mode("auto")
    assert c.decide(0.0, drive).vx == 0.7
    c.set_estop(True)
    assert c.decide(0.0, forbidden).source == "estop"


@pytest.mark.parametrize("event", ["estop", "reset", "auto_and_back", "episode_end", "hold_and_back"])
def test_old_manual_command_never_resumes(ctl, event):
    ctl.submit(1.0, 0.0, 0.0)
    assert ctl.decide(0.0, drive).vx == 1.0
    if event == "estop":
        ctl.set_estop(True)
        ctl.set_estop(False)
        assert ctl.mode == "hold"
    elif event == "reset":
        ctl.new_episode()
    elif event == "episode_end":
        ctl.end_episode("success")
        with pytest.raises(CommandRefused):
            ctl.set_mode("manual")
        ctl.new_episode()
    elif event == "auto_and_back":
        ctl.set_mode("auto")
    else:
        ctl.set_mode("hold")
    ctl.set_mode("manual")
    d = ctl.decide(0.0, drive)
    assert (d.vx, d.wz, d.source) == (0.0, 0.0, "hold")


@pytest.mark.parametrize("wall,sim", [(0.31, 0.0), (0.0, 0.31), (0.0, -1.0)])
def test_deadman_on_either_clock(ctl, wall, sim):
    ctl.submit(1.0, 0.5, 5.0)
    ctl.clock.t += wall
    assert ctl.decide(5.0 + sim, drive).vx == 0.0


def test_stale_generation_is_refused(ctl):
    old = ctl.generation
    ctl.set_mode("hold")
    ctl.set_mode("manual")
    with pytest.raises(CommandRefused, match="stale generation"):
        ctl.submit(1.0, 0.0, 0.0, generation=old)


@pytest.mark.parametrize("bad", [math.nan, math.inf, "1", None, True])
def test_bad_values_are_refused_and_change_nothing(ctl, bad):
    with pytest.raises(CommandRefused):
        ctl.submit(bad, 0.0, 0.0)
    assert ctl.decide(0.0, drive).vx == 0.0
    assert ctl.submit(9.0, -9.0, 0.0) == (1.0, -1.0)


def test_estop_survives_reset_and_mode_requests(ctl):
    ctl.set_estop(True)
    ctl.new_episode("auto")
    assert ctl.estop and ctl.decide(0.0, drive).source == "estop"
    with pytest.raises(CommandRefused):
        ctl.set_mode("auto")


def test_nonfinite_autonomy_is_not_executed():
    c = CommandAuthority()
    c.set_mode("auto")
    assert c.decide(0.0, lambda: (math.nan, 0.0)).vx == 0.0


# ---- the same rules through the running simulation --------------------------------------------
class Drive:
    """A policy that always wants to move, so any motion after a stop is the runner's fault."""

    def predict(self, obs, deterministic=True):
        return np.array([1.0, 0.0], dtype=np.float32), None


def _runner(goal=(15.0, 0.0)):
    from embr_twin.api.server import SimRunner
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    r = SimRunner(policy=Drive(), env=QuailRidgeNavEnv(EnvConfig(scene_prior=None)))
    r.reset(seed=1, goal=goal, mode="hold")
    return r


def _speed(r):
    return abs(r.env._tsim.sim.snapshot()[0].actual_vx_body)


@needs_sim
def test_deadman_stops_the_body_within_half_a_second():
    r = _runner()
    r.set_mode("manual")
    for _ in range(10):
        r.command(1.0, 0.0)
        r.tick()
    assert _speed(r) > 0.25
    t0 = r.sim_time()
    r.control._cmd = (*r.control._cmd[:2], r.control._cmd[2] - 1.0, r.control._cmd[3])  # the client went away
    while _speed(r) > 0.02:
        r.tick()
        assert r.sim_time() - t0 <= 0.5


@needs_sim
def test_goal_ends_motion_and_the_finished_episode_is_not_stepped():
    r = _runner(goal=(1.8, 0.0))
    r.env._tsim.reset(0.0, 0.0, 0.0)
    r.reset(seed=1, goal=(1.8, 0.0), mode="hold")
    r.env.goal = r.env.goal * 0 + np.array([1.5 * math.cos(r.env._spawn[2]), 1.5 * math.sin(r.env._spawn[2])])
    r.set_mode("auto")
    for _ in range(60):
        r.tick()
        if r.control.terminal:
            break
    assert r.control.terminal == "success"
    t_end = r.env.t
    for _ in range(5):
        r.tick()
    assert r.last_decision.source == "terminal" and r.env.t == t_end and _speed(r) < 0.02
    with pytest.raises(RuntimeError):
        r.env.step([0.0, 0.0])


@needs_sim
def test_lidar_dropout_is_unknown_space_and_latches():
    r = _runner()
    r.set_mode("auto")
    for _ in range(8):
        r.tick()
    assert _speed(r) > 0.25
    x0 = np.array(r.env._tsim.sim.snapshot()[0].root_pos[:2])
    r.env._tsim.sim.sensors.lidar_dropout = True
    t0 = r.sim_time()
    r.tick()
    lid = r.obs[r.env.obs_layout["lidar"]]
    assert (lid == -1.0).all() and not r.env.view().lidar_valid  # never 21 clear rays
    while _speed(r) > 0.02:
        r.tick()
    assert r.sim_time() - t0 <= 0.5
    assert np.linalg.norm(np.array(r.env._tsim.sim.snapshot()[0].root_pos[:2]) - x0) < 0.15  # was 0.626 m
    assert r.env.supervisor.fault == "lidar_dropout" and r.control.mode == "hold"
    assert not r.rearm()  # still blind
    r.env._tsim.sim.sensors.lidar_dropout = False
    r.tick()
    assert r.env.supervisor.fault  # a good scan alone does not resume motion
    with pytest.raises(CommandRefused):
        r.set_mode("auto")
    assert r.rearm()
    r.tick()
    assert r.last_decision.source == "hold"
    r.set_mode("auto")
    r.tick()
    assert r.last_decision.vx == 1.0


@needs_sim
def test_estop_wins_over_arrival():
    r = _runner()
    r.set_mode("auto")
    r.tick()
    r.set_estop(True)
    r.control.end_episode("success")
    r.tick()
    assert r.last_decision.source == "estop" and r.env._request == (0.0, 0.0)
    for _ in range(5):
        r.tick()
    assert abs(r.env.estimator.v) < 0.02  # stopped; the wheels may still be asked for torque that holds the slope


@needs_sim
def test_http_refuses_bad_requests():
    from embr_twin.api.server import serve

    srv, runner = serve(port=0, policy="baseline", prior=None, mode="hold")

    def post(path, raw):
        q = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", data=raw.encode(), method="POST")
        try:
            with urllib.request.urlopen(q, timeout=10) as f:
                return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        assert post("/mode", '{"mode":"manual"}')[0] == 200
        for bad in ('{"vx":NaN}', '{"vx":"fast"}', '[1,2]', '{"vx":1e999}'):
            assert post("/command", bad)[0] == 400
        assert post("/command", '{"vx":1,"generation":0}')[0] == 409
        assert post("/estop", '{"on":"no"}')[0] == 400
        assert post("/estop", "{}")[1]["estop"] is True
        assert post("/mode", '{"mode":"auto"}')[0] == 409
        assert post("/estop", '{"on":false}')[1]["mode"] == "hold"
        assert post("/reset", '{"seed":"x"}')[0] == 400
    finally:
        srv.shutdown()
        runner.stop()
