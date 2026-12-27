"""Gate R1: the existing rover drives by physics alone. Run from the repository root."""
import json
from pathlib import Path

import numpy as np
import pytest

from embr_twin.checks import r1_baseline as r1

METRICS = Path(__file__).resolve().parents[4] / "embr_harness/evidence/R1_rover_baseline/metrics.json"


@pytest.fixture(scope="module")
def run():
    return r1.measure()


def test_forward_moves_forward_and_straight(run):
    m, T = run
    assert m["cad_forward_dx_m_4s"] >= 0.3
    r = T["forward"]["rows"]
    assert abs(r[-1, 2] - r[0, 2]) < 0.1 * m["cad_forward_dx_m_4s"]
    assert np.all(np.diff(r[25:, 1]) > -1e-4)  # no jumps back once rolling


def test_reverse_moves_backward(run):
    assert run[0]["cad_reverse_dx_m_4s"] <= -0.1


def test_turn_rotates_left_without_driving_away(run):
    m, T = run
    assert m["cad_turn_abs_dyaw_rad_4s"] >= 0.5
    y, r = T["turn"]["yaw"], T["turn"]["rows"]
    assert y[-1] > y[0]  # positive request = counter-clockwise
    assert np.hypot(*(r[-1, 1:3] - r[0, 1:3])) < 0.3


def test_brake_stops_a_moving_rover(run):
    m, T = run
    v = T["brake"]["rows"][:, 5]
    assert v[:200].max() > 0.1  # it was moving
    assert m["cad_brake_speed_after_2s_m_s"] <= 0.02


def test_motion_is_finite_and_continuous(run):
    m, T = run
    assert m["nonfinite_count"] == 0
    for t in T.values():
        step = np.linalg.norm(np.diff(t["rows"][:, 1:4], axis=0), axis=1)
        assert step.max() < 0.02  # 1 m/s at 50 Hz; a teleport would show


def test_no_pose_writes_and_the_detector_can_fail(run):
    assert run[0]["root_pose_writes_while_driving"] == 0
    sim = r1.physics.Simulator(r1.RobotParams(morphology="cad"))
    with r1.PoseWatch(sim) as w:
        sim.step_control_tick()
        sim.data.qpos[sim._root_qposadr] += 0.01
        sim.step_control_tick()
    assert w.writes == 1


def test_flipped_drive_sign_would_be_caught(monkeypatch):
    real = r1.physics.Simulator.drive
    monkeypatch.setattr(r1.physics.Simulator, "drive", lambda s, vx, wz, source="x": real(s, -vx, -wz, source))
    r = r1.trajectory([(1, 0, 4)])["rows"]
    assert r[-1, 1] - r[0, 1] < 0.3


def test_metrics_file_matches_this_code(run):
    """The committed metrics must be what the checked-out simulator produces now."""
    d = json.loads(METRICS.read_text())
    assert d["provenance"]["simulator_source_sha256"] == r1.source_hash()
    for k, v in run[0].items():
        assert d[k] == pytest.approx(v, abs=0.02), k
