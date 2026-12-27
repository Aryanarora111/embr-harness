"""Local backend API: state comes from the simulation; manual mode and e-stop work."""
import json
import time
import urllib.request

import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


def _req(port, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                               headers={"Content-Type": "application/json"}, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_api_end_to_end():
    from embr_twin.api.server import serve

    srv, runner = serve(port=0, speed=8.0)
    port = srv.server_address[1]
    try:
        assert _req(port, "/health")[1]["ok"]
        s1 = _req(port, "/state")[1]
        time.sleep(1.0)
        s2 = _req(port, "/state")[1]
        assert s2["sim_time"] > s1["sim_time"]  # it is live
        assert "TRUTH" in s2["truth_pose_LABEL"] and len(s2["lidar"]["ranges"]) == 21
        assert _req(port, "/command", {"vx": 1, "wz": 0})[0] == 409  # auto mode refuses manual commands
        assert _req(port, "/mode", {"mode": "manual"})[1]["mode"] == "manual"
        assert _req(port, "/command", {"vx": 1, "wz": 0})[1]["command"] == [1.0, 0.0]
        assert _req(port, "/estop", {"on": True})[1]["estop"] is True
        time.sleep(0.5)
        assert _req(port, "/state")[1]["last_action"] == [0.0, 0.0]
        sc = _req(port, "/scene")[1]
        assert "summary" in sc and "trees" in sc
        tr = _req(port, "/terrain?stride=8")[1]
        assert len(tr["heights"]) == 21
        for q in ("abc", "0", "-3", "1e9"):
            assert _req(port, f"/terrain?stride={q}")[0] == 400
        for bad in ({"seed": 1.5}, {"seed": -1}, {"goal": [1]}, {"goal": [500, 0]}, {"centre": ["a", 1]}, {"mode": "fly"}):
            assert _req(port, "/reset", bad)[0] == 400, bad
        assert _req(port, "/reset", {"seed": 4})[1]["ok"]
    finally:
        srv.shutdown()
        runner.stop()


def test_unknown_numbers_are_null_not_nan():
    from embr_twin.api.server import clean

    assert clean({"a": float("nan"), "b": [float("inf"), 1.0]}) == {"a": None, "b": [None, 1.0]}
