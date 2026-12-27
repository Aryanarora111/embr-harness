"""Gate G_api: the backend contract, checked against a real server process over HTTP and WebSocket."""
import json
import math
import time

import numpy as np
import pytest

from embr_twin.api.envelope import numbers_without_provenance
from embr_twin.api.models import StateMessage
from embr_twin.checks import api_metrics
from embr_twin.checks.app_server import ROOT, AppServer, Stream, strict_json


@pytest.fixture(scope="module")
def srv():
    with AppServer() as s:
        yield s


def test_stream_is_fast_versioned_and_never_nan(srv):
    m = api_metrics.api(srv, 8.0)
    assert m["ws_snapshot_hz"] >= 10 and m["details"]["gap_ms_max"] < 1000
    assert m["nan_in_json"] == 0 and m["schema_version_present"]
    assert m["details"]["sim_seconds"] > 2  # the numbers move because the simulation runs
    assert m["details"]["distinct_states"] > 60


def test_only_this_computer_and_this_page_are_served(srv):
    assert api_metrics.api_bind(srv)
    for host in ("evil.example", "evil.example:80", f"127.0.0.1.evil.example:{srv.port}"):
        assert srv.http.get("/api/health", headers={"Host": host}).status_code == 403, host
    assert srv.http.get("/api/health", headers={"Host": f"localhost:{srv.port}"}).status_code == 200
    cross = {"Origin": "http://evil.example"}
    assert srv.http.post("/api/sessions", json={"scenario": "quail-drive"}, headers=cross).status_code == 403
    with srv.session() as s:
        url = srv.url.replace("http", "ws") + s["ws"]
        with pytest.raises(Exception) as e, Stream(url, origin="http://evil.example") as ws:
            ws.recv(3)
        assert "403" in str(e.value) or "1008" in str(e.value), e.value
        with Stream(url, origin=srv.url) as ws:
            assert ws.recv()["type"] in ("state", "events", "coverage")


def test_messages_match_the_schema_and_carry_provenance(srv):
    with srv.session("quail-search", 11, "classical") as s, srv.stream(s) as ws:
        for _ in range(5):
            StateMessage.model_validate(ws.state())
        m = ws.state(lambda q: q["mission"]["state"] != "PREFLIGHT")
        assert m["values"]["battery"] == {**m["values"]["battery"], "value": None, "provenance": "UNKNOWN"}
        assert numbers_without_provenance(m) == []
        cov = ws.until(lambda q: q["type"] == "coverage")
        assert len(cov["seen"]) == cov["nx"] * cov["ny"]
    tampered = json.loads(json.dumps(m))
    del tampered["values"]["speed"]["provenance"]
    assert numbers_without_provenance(tampered)  # the walk can fail


def test_every_read_endpoint_labels_its_numbers(srv):
    with srv.session() as s:
        sid = s["session_id"]
        for p in ("/api/health", "/api/worlds", "/api/registry", "/api/forecasts", "/api/trails/quail_ridge", "/api/sessions", f"/api/sessions/{sid}/state", f"/api/sessions/{sid}/world",
                  f"/api/sessions/{sid}/debrief", f"/api/terrain/session-{sid}/manifest", "/api/terrain/hrdem1m/manifest"):
            assert numbers_without_provenance(srv.get(p)) == [], p
    reg = srv.get("/api/registry")["parameters"]
    seed = json.loads((ROOT / "embr_harness/spec/parameter_registry.seed.json").read_text())["parameters"]
    assert len(reg) == len(seed) and {p["id"] for p in reg} == {p["id"] for p in seed}
    unknown = [p for p in reg if p["source_kind"] == "UNKNOWN"]
    assert unknown and all(p["value"]["value"] is None for p in unknown)


def test_heights_are_the_array_physics_uses(srv):
    from embr_twin.api.scenarios import ScenarioStore
    from embr_twin.api.session import Session

    with srv.session("quail-drive", 7) as s:
        tid = s["terrain_id"]
        man, r = srv.get(f"/api/terrain/{tid}/manifest"), srv.http.get(f"/api/terrain/{tid}/heights")
    g = man["grid"]
    served = np.frombuffer(r.content, "<f4").reshape(g["nrow"], g["ncol"])
    mine = Session(ScenarioStore().get("quail-drive"), 7, "hold", live=False)  # the same world, compiled again here
    ts = mine.env._tsim
    raw = ts.sim.model.hfield_data[ts.sim.model.hfield_adr[ts.hfield_id]:][:served.size].reshape(served.shape).astype(float)
    size, z0 = ts.sim.model.hfield_size[ts.hfield_id], float(ts.sim.model.geom_pos[ts.sim.model.geom_type == 1][0][2])
    physics = np.flipud(raw * size[2] + z0)  # MuJoCo stores the south row first; the endpoint sends north first
    mine.env.close()
    assert np.ptp(served) > 0.5 and not np.allclose(served, served[::-1], atol=0.05)  # a flip would show
    assert np.abs(served - physics).max() < 1e-5
    # the overview map is the terrain file itself
    from embr_twin.api.scenarios import dem
    d, r = dem("hrdem1m"), srv.http.get("/api/terrain/hrdem1m/heights?stride=20")
    part = d.heights[::20, ::20]
    assert np.allclose(np.frombuffer(r.content, "<f4").reshape(part.shape), part - d.manifest["stats_m"]["min"], atol=1e-3)


def test_scenarios_are_validated_and_versioned(srv):
    spec = {k: v for k, v in srv.get("/api/scenarios/quail-drive").items() if k not in ("schema_version", "version", "status", "origin", "created_utc")}
    spec |= {"id": "my-drive", "title": "My drive", "obstacles": []}
    assert srv.post("/api/scenarios", spec, 201)["version"] == 1
    assert srv.post("/api/scenarios", spec | {"title": "My drive again"}, 201)["version"] == 2
    assert srv.get("/api/scenarios/my-drive?version=1")["title"] == "My drive"  # the old version stays
    assert srv.get("/api/scenarios/my-drive")["title"] == "My drive again"
    assert (srv.runs / "scenarios/my-drive/v2.json").exists()
    for bad in ({"id": "quail-drive"}, {"id": "../x"}, {"rover": "hoverboard"}, {"terrain_id": "mars"}, {"time_budget_s": -5}, {"surprise": 1},
                {"random_parameters": [{"name": "no.such", "distribution": "fixed", "value": 1, "source": "test"}]}, {"friction_zones": [{"mu": 0.1}]},
                {"start": {"mode": "fixed", "E": 0.0, "N": 0.0}}):
        r = srv.http.post("/api/scenarios", json=spec | bad)
        assert r.status_code == 422 and strict_json(r.text)["error"], (bad, r.status_code, r.text[:200])
    assert srv.http.get("/api/scenarios/none-such").status_code == 404


def test_teleop_sequence_deadman_and_one_driver(srv):
    with srv.session("quail-drive", 2_000_003, "manual") as s, srv.stream(s) as a, srv.stream(s) as b:
        a.state()
        for k in (1, 2, 3):
            a.send(type="teleop", left=0.5, right=0.5, seq=k)
        a.state(lambda m: m["control"]["source"] == "manual" and m["control"]["last_teleop_seq"] == 3)
        a.send(type="teleop", left=1, right=1, seq=2)
        assert "stale" in a.until(lambda m: m["type"] == "error")["reason"]
        a.send(type="teleop", left=0.5, right=0.5, seq=10)
        b.send(type="teleop", left=-1, right=-1, seq=1)
        assert "another client" in b.until(lambda m: m["type"] == "error")["reason"]
        for bad in ({"left": 2, "right": 0}, {"left": "x", "right": 0}, {"left": 0.1}):
            a.send(type="teleop", seq=99, **bad)
            assert a.until(lambda m: m["type"] == "error")["status"] == 400
        # nothing more is sent: the deadman stops the rover
        a.state(lambda m: m["control"]["source"] == "hold", 5)
        t = a.state()["t"]
        assert abs(a.state(lambda m: m["t"] > t + 1.0)["values"]["speed"]["value"]) < 0.05


def test_truth_is_a_separate_channel_that_must_be_asked_for(srv):
    with srv.session("quail-search", 11, "classical") as s, srv.stream(s) as ws:
        t0 = time.monotonic()
        types = set()
        while time.monotonic() - t0 < 1.5:
            types.add(ws.recv()["type"])
        assert "debug_truth" not in types and "state" in types
        ws.send(type="debug_truth", on=True)
        t = ws.until(lambda m: m["type"] == "debug_truth")
        assert "GROUND TRUTH" in t["label"] and len(t["hotspots"]) == 3
        st = ws.state()
        assert not {"hotspots", "ground_friction", "estimate_error_m"} & set(json.dumps(st).replace('"', " ").split())


def test_unverified_policies_are_refused_with_the_reason(srv):
    from embr_twin.api import gates

    with srv.session("quail-drive", 5) as s:
        for name, gate in gates.LEARNED.items():
            if gates.gate_status(gate) == "VERIFIED":
                continue
            r = srv.http.post(f"/api/sessions/{s['session_id']}/control", json={"mode": name})
            assert r.status_code == 409 and gate in r.text and "not verified" in r.text
            assert srv.http.post("/api/sessions", json={"scenario": "quail-drive", "controller": name}).status_code == 409
            assert srv.http.post("/api/campaigns", json={"scenario": "quail-drive", "n": 1, "controllers": [name]}).status_code == 409
            assert srv.http.post("/api/replays", json={"scenario": "quail-drive", "controller": name}).status_code == 409
        assert srv.get(f"/api/sessions/{s['session_id']}/state")["control"]["mode"] == "hold"  # no fallback drove off
        shown = {c["name"]: c for c in srv.get(f"/api/sessions/{s['session_id']}/controllers")}
        assert shown["classical"]["available"] and all(shown[n]["reason"] for n in gates.LEARNED if not shown[n]["available"])


def test_campaign_counts_intervals_conditioning_and_cancel(srv):
    jid = srv.post("/api/campaigns", {"scenario": "quail-drive", "n": 3, "controllers": ["classical", "baseline"], "seed_base": 2_000_000}, 202)["id"]
    slow = srv.post("/api/campaigns", {"scenario": "quail-search", "n": 50, "controllers": ["classical"]}, 202)["id"]
    assert srv.job(jid)["state"] == "done"
    c = srv.get(f"/api/campaigns/{jid}")
    for r in c["results"]:
        k, n, (lo, hi) = r["success"]["count"]["value"], r["finished"]["value"], r["success"]["ci95"]["value"]
        assert n == 3 and k == sum(q["outcome"] == "success" for q in r["seeds"])
        z, p = 1.959964, k / n  # Wilson score interval, written out here on purpose
        mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        assert math.isclose(lo, max(0, mid - half), abs_tol=1e-4) and math.isclose(hi, min(1, mid + half), abs_tol=1e-4)
        assert f"{int(k)} of {int(n)}" in r["conditioning"] and "conditional on" in r["conditioning"] and "not the chance" in r["conditioning"]
    ends = [{o["name"]: o["count"]["value"] for o in r["outcomes"]} for r in c["results"]]
    assert ends[0].keys() == ends[1].keys() and all(sum(e.values()) == 3 for e in ends)  # zeros are counted, not left out
    assert [q["seed"] for q in c["results"][0]["seeds"]] == [2_000_000, 2_000_001, 2_000_002]
    assert c["paired"]["pairs"]["value"] == 3 and numbers_without_provenance(c) == []
    while srv.get(f"/api/campaigns/{slow}")["state"] == "queued":
        time.sleep(0.1)
    t0 = time.monotonic()
    srv.post(f"/api/campaigns/{slow}/cancel")
    assert srv.job(slow, 30)["state"] == "cancelled" and time.monotonic() - t0 < 15
    assert srv.get(f"/api/campaigns/{slow}")["results"][0]["finished"]["value"] < 50
    r = srv.http.post("/api/campaigns", json={"scenario": "quail-drive", "n": 10, "controllers": ["classical"], "seed_base": 4_999_995})
    assert r.status_code == 422 and "held-out" in r.text


def test_search_session_exposes_mission_registry_and_log(srv):
    with srv.session("quail-search", 11, "classical", 8.0) as s, srv.stream(s) as ws:
        m = ws.state(lambda q: q["tracks"]["registered"], 90)  # the first confirmed hot spot
        t = m["tracks"]["registered"][0]
        assert m["values"]["hotspots_registered"]["value"] == 1 and m["values"]["area_seen"]["value"] > 0
        ws.send(type="debug_truth", on=True)
        truth = ws.until(lambda q: q["type"] == "debug_truth")
        near = min(math.hypot(h["x"] - t["x"], h["y"] - t["y"]) for h in truth["hotspots"])
        assert near < 1.0, "the registered spot is where a hot spot really is"
        log = [e["text"] for e in srv.get(f"/api/sessions/{s['session_id']}")["events"]]
        assert any("register" in e.lower() for e in log) and any(e.startswith("Heat seen") for e in log)


def test_openapi_schema_is_the_committed_one():
    from embr_twin.api.app import schema

    f = ROOT / "embr_autonomy/twin/web/src/api/schema.json"
    assert json.loads(schema()) == json.loads(f.read_text()), "run: python -m embr_twin.api.app --export-schema <file> and npm run types"
