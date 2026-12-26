"""Gate G_manual_override: a person takes over at any time, and the e-stop beats everything."""
import time

import pytest

from embr_twin.checks import api_metrics
from embr_twin.checks.app_server import AppServer, chromium, node


@pytest.fixture(scope="module")
def srv():
    with AppServer() as s:
        yield s


def test_takeover_from_moving_autonomy_moves_the_rover(srv):
    m = api_metrics.manual_override(srv)
    assert m["details"]["autonomy_speed_before_m_s"] > 0.15  # autonomy was driving forwards
    assert m["manual_pose_change_m"] >= 0.2 and m["details"]["driven_along_heading_m"] < -0.2  # the person reversed it
    assert m["override_latency_s"] <= 0.2


def test_estop_acts_within_100_ms_and_latches(srv):
    with srv.session("quail-drive", 2_000_003, "classical") as s, srv.stream(s) as ws:
        base = f"/api/sessions/{s['session_id']}"
        ws.state(lambda m: m["values"]["speed"]["value"] > 0.2, 30)
        waits = []
        for _ in range(3):
            t0 = time.monotonic()
            ws.send(type="estop")
            ws.state(lambda m: m["supervisor"]["estop"])
            waits.append(time.monotonic() - t0)
            t = ws.state()["t"]
            ws.state(lambda m: m["t"] > t + 0.6)
            srv.post(base + "/reset_estop")
            srv.post(base + "/control", {"mode": "classical"})
            ws.state(lambda m: m["values"]["speed"]["value"] > 0.1, 30)
        assert sorted(waits)[1] < 0.1, waits  # median of three, on a shared machine
        srv.post(base + "/estop")
        ws.state(lambda m: m["supervisor"]["estop"])
        for r in (srv.http.post(base + "/control", json={"mode": "classical"}), srv.http.post(base + "/control", json={"mode": "manual"})):
            assert r.status_code == 409 and "e-stop" in r.text.lower()
        last = ws.drive(1, 1, 2.0)  # sticks do nothing either
        assert last["supervisor"]["estop"] and abs(last["values"]["speed"]["value"]) < 0.02
        srv.post(base + "/reset_estop")
        m = ws.state(lambda m: not m["supervisor"]["estop"])
        assert m["control"]["mode"] == "hold"  # resetting never starts motion again by itself
        x0 = api_metrics.position(m)
        t = m["t"]
        assert abs(api_metrics.position(ws.state(lambda m: m["t"] > t + 1.5)) - x0).max() < 0.05


def test_letting_go_or_losing_the_page_stops_the_rover(srv):
    with srv.session("quail-drive", 2_000_003, "manual") as s, srv.stream(s) as watch:
        with srv.stream(s) as ws:
            assert ws.drive(1, 1, 2.5)["values"]["speed"]["value"] > 0.15
        t0 = time.monotonic()  # the connection is gone while the stick was still forward
        watch.raw.clear()
        t = srv.get(f"/api/sessions/{s['session_id']}/state")["t"]
        m = watch.state(lambda m: m["t"] >= t and m["control"]["source"] == "hold", 5)
        assert time.monotonic() - t0 < 2
        t = m["t"]
        assert abs(watch.state(lambda m: m["t"] > t + 1.0)["values"]["speed"]["value"]) < 0.05


def test_commands_from_before_a_change_of_authority_are_void(srv):
    with srv.session("quail-drive", 2_000_003, "manual") as s, srv.stream(s) as ws:
        g = ws.state()["control"]["generation"]
        base = f"/api/sessions/{s['session_id']}"
        srv.post(base + "/control", {"mode": "hold"})
        ws.stick(1, 1)
        assert "manual" in ws.until(lambda m: m["type"] == "error")["reason"]
        srv.post(base + "/control", {"mode": "manual"})
        ws.stick(1, 1, generation=g)
        assert ws.until(lambda m: m["type"] == "error")["status"] == 409
        now = ws.state(lambda m: m["control"]["generation"] > g)["control"]["generation"]
        ws.stick(1, 1, generation=now)
        ws.state(lambda m: m["control"]["source"] == "manual")


@pytest.mark.skipif(node() is None or chromium() is None, reason="Node or Chromium is not installed")
def test_browser_keyboard_drives_and_space_stops(tmp_path):
    r = api_metrics.e2e(tmp_path, grep="@manual")
    assert len(r["tests"]) >= 2, r["errors"]
    assert all(t["ok"] for t in r["tests"].values()), r["tests"]
    assert r["measured"]["estop"]["key_to_latched_ms"] < 500 and r["measured"]["estop"]["moved_after_stop_m"] < 0.1
