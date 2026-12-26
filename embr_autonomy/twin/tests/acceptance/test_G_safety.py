"""Gate G_safety: no command source gets around the supervisor, and the rover really stops, not only its command."""
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks.metrics import g_safety as g  # noqa: E402


@pytest.mark.parametrize("source", ["auto", "manual"])
@pytest.mark.parametrize("how,fault", [("dropout", "lidar_dropout"), ("frozen", "lidar_stale")])
def test_the_rover_stands_still_soon_after_the_scan_stops(source, how, fault):
    s = g.stale_sensor(source, how)
    assert s["speed_before"] > 0.3 and s["fault"] == fault and s["stop_s"] <= 0.5, s


def test_too_steep_trips_at_once_and_stays_tripped():
    t = g.tilt()
    assert t == {"fault": "tilt", "late_s": pytest.approx(0.0, abs=g.TICK_S + 1e-9), "nothing_allowed_after": True, "rearm_refused_on_the_bank": True}


def test_estop_latches_until_a_person_releases_it_and_then_the_rover_waits():
    e = g.estop()
    assert e["speed_before"] > 0.3 and e["stop_s"] <= 0.5 and e["requests_refused"] == 3
    assert e["speed_while_latched"] < g.STILL_M_S and e["speed_after_release"] < g.STILL_M_S and e["mode_after_release"] == "hold"


@pytest.mark.parametrize("source", ["auto", "manual"])
def test_what_reaches_the_wheels_is_what_the_supervisor_allowed(source):
    assert g.covered(g.uses_supervisor(source), manual=source == "manual")


def test_a_way_around_the_supervisor_would_be_caught(monkeypatch):
    real = g.runner

    def bypassed(*a, **k):
        r = real(*a, **k)
        r.env.cfg.safety = False
        return r

    monkeypatch.setattr(g, "runner", bypassed)
    assert not g.covered(g.uses_supervisor("auto"), manual=False)


def test_letting_go_of_the_stick_stops_the_rover():
    d = g.deadman()
    assert d["speed_before"] > 0.3 and d["stop_s"] <= 0.5, d
