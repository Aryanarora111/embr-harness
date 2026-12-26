"""Gate G_replay_compare: recorded episodes re-run exactly through physics, and two can be compared fairly."""
import json
import shutil

import numpy as np
import pytest

from embr_twin.checks import api_metrics
from embr_twin.checks.app_server import AppServer


@pytest.fixture(scope="module")
def srv():
    with AppServer() as s:
        yield s


@pytest.fixture(scope="module")
def m(srv):
    return api_metrics.replay_compare(srv)


def test_replays_repeat_every_pose_even_with_a_person_in_the_loop(m):
    assert m["replay_pose_max_err_m"] <= 1e-9
    d = m["details"]
    assert {"autonomy", "manual", "e-stop"} <= set(d["live_sources"])  # the recording really contained an intervention
    assert all(r["ticks"] > 200 for r in d["replays"].values())


def test_same_world_makes_a_paired_comparison(m, srv):
    assert m["paired_comparison_ok"]
    a, b = m["ids"]["classical"], m["ids"]["baseline"]
    c = srv.get(f"/api/replays/compare?a={a}&b={b}")
    pa, pb = (srv.get(f"/api/replays/{r}/series?hz=10")["columns"] for r in (a, b))
    n = min(len(pa["px"]), len(pb["px"]))
    sep = np.hypot(np.subtract(pa["px"][:n], pb["px"][:n]), np.subtract(pa["py"][:n], pb["py"][:n]))
    assert abs(sep.max() - c["max_separation"]["value"]) < 0.02
    first = pa["t"][int(np.argmax(sep > c["divergence_threshold"]["value"]))] - pa["t"][0]
    assert abs(first - c["diverged_at"]["value"]) <= 0.15


def test_different_worlds_are_not_called_a_pair(m, srv):
    other = srv.job(srv.post("/api/replays", {"scenario": "quail-drive", "seed": 2_000_001, "controller": "classical"})["job_id"])["replay_id"]
    c = srv.get(f"/api/replays/compare?a={m['ids']['classical']}&b={other}")
    assert c["same_world"] is False and "not a paired comparison" in c["note"]


def _tampered(srv, rid, name, change):
    src, dst = srv.runs / "replays" / rid, srv.runs / "replays" / name
    shutil.copytree(src, dst)
    with np.load(src / "episode.npz") as z:
        rows, h = z["rows"].copy(), z["heights"]
    meta = json.loads((src / "meta.json").read_text()) | {"id": name}
    change(rows, meta)
    np.savez_compressed(dst / "episode.npz", rows=rows, heights=h)
    (dst / "meta.json").write_text(json.dumps(meta))
    return srv.job(srv.post(f"/api/replays/{name}/verify")["job_id"])


def test_a_changed_command_or_seed_is_not_exact(m, srv):
    def nudge(rows, meta):
        assert rows[400, 2] != 0
        rows[400, 2] *= 0.99  # one tick, one percent

    def reseed(rows, meta):
        meta["seed"] += 1

    a = _tampered(srv, m["ids"]["baseline"], "tampered-command", nudge)["result"]
    assert a["exact"] is False and a["max_position_error"]["value"] > 1e-9
    b = _tampered(srv, m["ids"]["baseline"], "tampered-seed", reseed)["result"]
    assert b["exact"] is False and b["world_matches"] is False


def test_a_changed_scene_prior_is_refused(m, srv):
    def stale(rows, meta):
        meta["prior_sha256"] = "0" * 64

    j = _tampered(srv, m["ids"]["baseline"], "tampered-prior", stale)
    assert j["state"] == "failed" and "prior changed" in j["message"]
