"""Gate G_mission: one whole mission watched closely, and a judge that cannot be talked into a success.

The success rate over 12 worlds is measured by checks/metrics/g_mission.py.
"""
import copy
import math

import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import g_mission as g  # noqa: E402
from embr_twin.checks.sensor_only import Recorder, oracle_reads  # noqa: E402
from embr_twin.eval import mission  # noqa: E402
from embr_twin.mission import executive  # noqa: E402

DEVELOPMENT = 3_100_000  # not one of the worlds of the gate


@pytest.fixture(scope="module")
def run():
    """A mission, with everything the autonomy saw."""
    tape, real, act = [], executive.SearchMission, executive.SearchMission.act

    def recorded(self, view):
        if not tape:
            tape.append(Recorder(self))
            tape[0].policy = type("Act", (), {"act": staticmethod(lambda v: act(self, v))})
            tape[0].order = self.order
        return tape[0].act(view)

    real.act = recorded
    try:
        row = mission.run_one(DEVELOPMENT)
    finally:
        real.act = act
    return row, tape[0]


def test_the_rover_finds_all_spots_once_and_comes_home(run):
    r = run[0]
    assert r["success"] and r["unique_hotspots"] == 3 and r["genuine_repeat_rejections"] >= 1, {k: r[k] for k in ("state", "reason", "leaned", "missed")}
    assert r["home_error_m"] <= 1.0 and r["false_registrations"] == r["double_registrations"] == 0
    # The judge's distances are to the hidden truth, which the report does not hold.
    for rec in r["report"]["registered"]:
        assert min(math.dist((rec["x"], rec["y"]), (h["x"], h["y"])) for h in r["TRUTH_hotspots"]) <= mission.MATCH_M
    assert "TRUTH" not in str(r["report"])


def test_the_mission_decides_from_sensor_views_alone(run):
    tape = run[1]
    assert len(tape.views) > 500
    assert oracle_reads(tape.tape(), lambda: executive.SearchMission(tape.order)) == 0


def _judge(run, report=None, longest=0.0, **end):
    r = run[0]
    at_home = {"x": 0.0, "y": 0.0, "speed": 0.0, "home_x": 0.0, "home_y": 0.0, **end}
    return mission.adjudicate(r["TRUTH_hotspots"], report or r["report"], at_home, 0, longest_contact_s=longest)


def test_home_is_measured_and_not_believed(run):
    assert _judge(run)["success"]
    for lie in ({"x": 1.01}, {"speed": 0.2}):
        j = _judge(run, **lie)
        assert not j["home_reached"] and not j["success"]


def test_leaning_on_an_obstacle_is_not_a_success(run):
    ok, leaned = _judge(run, longest=mission.LEANING_S), _judge(run, longest=mission.LEANING_S + 0.2)
    assert ok["success"] and leaned["goals_met"] and not leaned["success"] and mission.LEANING_S == 10.0


def test_a_spot_found_twice_or_invented_is_not_a_success(run):
    for change in ("twice", "invented", "no repeat"):
        rep = copy.deepcopy(run[0]["report"])
        if change == "twice":
            rep["registered"].append({**rep["registered"][0], "key": "again", "t": 1e6})
        elif change == "invented":
            rep["registered"].append({**rep["registered"][0], "key": "ghost", "t": 1e6, "x": 60.0})
        else:
            rep["rejected_repeats"] = []
        assert not _judge(run, rep)["success"], change


def test_one_false_claim_of_home_fails_the_gate(run):
    good = run[0]
    assert g.gate_numbers([good] * 10)["home_reached"]
    liar = {**good, "home_reached": False, "success": False}
    assert not g.gate_numbers([good] * 9 + [liar])["home_reached"]
    assert g.gate_numbers([good] * 6 + [{**good, "success": False}] * 4)["seed_success_rate"] == 0.6
