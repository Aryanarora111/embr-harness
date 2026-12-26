"""Numbers for the backend and dashboard gates, measured on the running system.

    python -m embr_twin.checks.api_metrics [G_api G_frame_parity G_manual_override G_replay_compare G_frontend]

Each function starts from a real server process (checks/app_server.py) and returns the metrics the gate
asks for plus the details behind them. The acceptance tests call the same functions, so a metrics file
never says something the tests did not also check. Everything is simulated; nothing here describes the
physical rover.
"""
from __future__ import annotations

import base64
import json
import math
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from embr_twin.checks.app_server import ROOT, WEB, AppServer, chromium, ensure_web, node, strict_json

EVIDENCE = ROOT / "embr_harness" / "evidence"
GATES = ("G_api", "G_frame_parity", "G_manual_override", "G_replay_compare", "G_frontend")


# ---- G_api --------------------------------------------------------------------------------------------
def other_addresses() -> list[str]:
    """Addresses of this machine that are not loopback. No packet is sent."""
    out = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET: only selects the outgoing interface
            out.add(s.getsockname()[0])
        except OSError:
            pass
    try:
        out.update(a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(a for a in out if not a.startswith("127."))


def reachable(address: str, port: int) -> bool:
    try:
        with socket.create_connection((address, port), timeout=2):
            return True
    except OSError:
        return False


def api_bind(srv: AppServer) -> bool:
    """The port answers on loopback and on no other address of this machine."""
    return reachable("127.0.0.1", srv.port) and not any(reachable(a, srv.port) for a in other_addresses())


def api(srv: AppServer, seconds: float = 12.0) -> dict:
    """Stream rate and content while a search mission drives at real time with one client connected."""
    with srv.session("quail-search", 11, "classical") as s, srv.stream(s) as ws:
        ws.state()
        ws.raw.clear()
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds:
            ws.recv()
        raw = list(ws.raw)
        elapsed = time.monotonic() - t0
        last = ws.state()
    bad, states, versions = 0, [], set()
    for t, text in raw:
        try:
            m = strict_json(text)
        except ValueError:
            bad += 1
            continue
        versions.add(m.get("schema_version"))
        if m["type"] == "state":
            states.append((t, m["seq"], m["t"]))
    gaps = np.diff([t for t, _, _ in states])
    return {"ws_snapshot_hz": len(states) / elapsed, "nan_in_json": bad, "schema_version_present": versions == {last["schema_version"]},
            "bind_localhost_only": api_bind(srv),
            "details": {"messages": len(raw), "seconds": elapsed, "gap_ms_p50": 1e3 * float(np.median(gaps)), "gap_ms_max": 1e3 * float(gaps.max()),
                        "distinct_states": len({q for _, q, _ in states}), "sim_seconds": states[-1][2] - states[0][2],
                        "non_loopback_addresses_tried": len(other_addresses())}}


# ---- G_frame_parity -----------------------------------------------------------------------------------
def frame_parity(points: int = 4000, seed: int = 2_000_003) -> dict:
    """What the web app draws against what physics collides with, for one sampled world and one real drive."""
    import mujoco

    from embr_twin.api.scenarios import ScenarioStore
    from embr_twin.api.session import Session

    ensure_web()  # the drawing code runs on the installed three.js
    s = Session(ScenarioStore(Path(tempfile.gettempdir())).get("quail-drive"), seed, "classical", live=False)
    ts, h = s.env._tsim, s.heights()
    m, d, n = ts.sim.model, ts.sim.data, h.shape[0]
    half = s.env.belief.half_size
    rng = np.random.default_rng(0)
    xy = rng.uniform(-half + 0.01, half - 0.01, (points, 2))
    physics = np.full(points, np.nan)
    hf = int(np.flatnonzero(m.geom_type == mujoco.mjtGeom.mjGEOM_HFIELD)[0])
    for i, (x, y) in enumerate(xy):
        r = mujoco.mj_rayHfield(m, d, hf, np.array([x, y, 200.0]), np.array([0.0, 0.0, -1.0]))
        physics[i] = 200.0 - r if r >= 0 else np.nan
    # A real drive: poses and the places of the rover's own bodies and sensor sites, as MuJoCo has them.
    root = int(m.body("root").id)
    sites = [i for i in range(m.nsite) if int(m.site_bodyid[i]) == root]
    offs = [[0.0, 0.0, 0.0]] + [m.site_pos[i].tolist() for i in sites] + [[0.6, 0.45, 0.0], [-0.6, -0.45, 0.1]]
    poses, truth, yaws, ups = [], [], [], []
    for k in range(1500):
        s.tick()
        if k % 25:
            continue
        R = d.xmat[root].reshape(3, 3)
        poses.append({"pos": d.xpos[root].tolist(), "quat": d.xquat[root].tolist(), "offsets": offs})
        truth.append([d.xpos[root].copy()] + [d.site_xpos[i].copy() for i in sites] + [d.xpos[root] + R @ np.array(o) for o in offs[1 + len(sites):]])
        yaws.append(math.atan2(R[1, 0], R[0, 0]))
        ups.append(R[:, 2].copy())
    s.env.close()
    q = {"grid": {"nrow": n, "ncol": n, "dx": s.env.belief.spacing, "dy": s.env.belief.spacing}, "raycasts": 60,
         "heights_b64": base64.b64encode(h.astype("<f4").tobytes()).decode(), "points": xy.tolist(), "poses": poses}
    r = subprocess.run([node(), "tests/frame_parity.mjs"], cwd=WEB, input=json.dumps(q), capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stderr[-3000:])
    a = strict_json(r.stdout)
    drawn, formula = np.array(a["drawn"][:60], float), np.array(a["formula"], float)
    three = lambda v: np.array([v[0], v[2], -v[1]])  # noqa: E731 - the documented axes, written out independently
    err = max(float(np.linalg.norm(np.array(p) - three(t))) for P, T in zip(a["poses"], truth) for p, t in zip(P["points"], T))
    ang = lambda x, y: abs(math.degrees(math.remainder(x - y, 2 * math.pi)))  # noqa: E731
    head = max(max(ang(P["heading"], y), ang(P["yaw"], y)) for P, y in zip(a["poses"], yaws))
    up = max(float(np.linalg.norm(np.array(P[k]) - three(u))) for P, u in zip(a["poses"], ups) for k in ("up", "up_direct"))
    assert np.isfinite(physics).all() and np.isfinite(drawn).all()
    path = np.array([p["pos"] for p in poses])
    return {"visual_vs_physics_height_rmse_m": float(np.sqrt(np.mean((formula - physics) ** 2))), "pose_transform_err_m": err, "heading_err_deg": head,
            "details": {"height_max_abs_m": float(np.abs(formula - physics).max()), "drawn_mesh_vs_physics_max_m": float(np.abs(drawn - physics[:60]).max()),
                        "height_points": points, "relief_m": float(h.max() - h.min()), "poses": len(poses), "points_per_pose": len(offs), "up_vector_err": up,
                        "heading_range_deg": float(np.degrees(np.ptp(np.unwrap(yaws)))), "distance_driven_m": float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()),
                        "scenario": "quail-drive", "seed": seed}}


# ---- G_manual_override --------------------------------------------------------------------------------
def position(state: dict) -> np.ndarray:
    return np.array(state["robot"]["pos_enu"], float)


def manual_override(srv: AppServer, seed: int = 2_000_003) -> dict:
    """Take over from autonomy while it drives, reverse, stop with the e-stop. Times are wall clock at the client."""
    with srv.session("quail-drive", seed, "classical") as s, srv.stream(s) as ws:
        sid = s["session_id"]
        going = ws.state(lambda m: (m["values"]["speed"]["value"] or 0) > 0.15, 30)
        g0 = going["control"]["generation"]
        t0 = time.monotonic()
        srv.post(f"/api/sessions/{sid}/control", {"mode": "manual"})
        ws.stick(-1, -1)
        took = ws.state(lambda m: m["control"]["source"] == "manual" and m["control"]["generation"] > g0)
        latency = ws.raw[-1][0] - t0
        moved = ws.drive(-1, -1, 4.0)
        quat = took["robot"]["quat_wxyz"]
        yaw = math.atan2(2 * (quat[0] * quat[3] + quat[1] * quat[2]), 1 - 2 * (quat[2] ** 2 + quat[3] ** 2))
        step = position(moved) - position(took)
        along = float(step[0] * math.cos(yaw) + step[1] * math.sin(yaw))
        t1 = time.monotonic()
        srv.post(f"/api/sessions/{sid}/estop")
        halted = ws.state(lambda m: m["supervisor"]["estop"] and m["control"]["source"] == "estop")
        stop = ws.raw[-1][0] - t1
    return {"manual_pose_change_m": float(np.linalg.norm(step[:2])), "override_latency_s": latency,
            "details": {"driven_along_heading_m": along, "autonomy_speed_before_m_s": going["values"]["speed"]["value"], "estop_latency_s": stop,
                        "sim_time_of_override_s": took["t"], "estop_state": halted["supervisor"]["reason"], "seed": seed}}


# ---- G_replay_compare ---------------------------------------------------------------------------------
def replay_compare(srv: AppServer, seed: int = 2_000_003) -> dict:
    """Replay an episode a person interfered with, and compare two controllers in one world."""
    with srv.session("quail-drive", seed, "classical") as s, srv.stream(s) as ws:
        sid = s["session_id"]
        ws.state(lambda m: m["t"] > 3)
        srv.post(f"/api/sessions/{sid}/control", {"mode": "manual"})
        ws.drive(1.0, 0.2, 2.0)
        srv.post(f"/api/sessions/{sid}/estop")
        ws.state(lambda m: m["supervisor"]["estop"])
        time.sleep(0.5)
        srv.post(f"/api/sessions/{sid}/reset_estop")
        srv.post(f"/api/sessions/{sid}/control", {"mode": "classical"})
        t = ws.state(lambda m: m["control"]["mode"] == "auto")["t"]
        ws.state(lambda m: m["t"] > t + 3)
        live = srv.post(f"/api/sessions/{sid}/replay")["replay_id"]
    made = [srv.job(srv.post("/api/replays", {"scenario": "quail-drive", "seed": seed, "controller": c})["job_id"])["replay_id"]
            for c in ("classical", "baseline")]
    checks = {r: srv.job(srv.post(f"/api/replays/{r}/verify")["job_id"])["result"] for r in (live, *made)}
    c = srv.get(f"/api/replays/compare?a={made[0]}&b={made[1]}")
    err = [r["max_position_error"]["value"] for r in checks.values()]
    kinds = srv.get(f"/api/replays/{live}/series?hz=50")["columns"]["kind"]
    return {"replay_pose_max_err_m": max(err), "paired_comparison_ok": bool(c["same_world"] and c["diverged_at"]["value"] is not None and
                                                                           all(r["exact"] for r in checks.values())),
            "details": {"replays": {("live, with manual and e-stop" if r == live else r.split("-")[3]): {"ticks": v["ticks_compared"]["value"],
                                    "max_position_error_m": v["max_position_error"]["value"]} for r, v in checks.items()},
                        "live_sources": sorted(set(kinds)), "diverged_at_s": c["diverged_at"]["value"], "max_separation_m": c["max_separation"]["value"],
                        "seed": seed}, "ids": {"live": live, "classical": made[0], "baseline": made[1]}}


# ---- browser ------------------------------------------------------------------------------------------
def e2e(out: Path, grep: str | None = None, screens: Path | None = None) -> dict:
    """Run the Playwright suite against its own real server. Returns results per test and what the tests measured."""
    ensure_web()
    out.mkdir(parents=True, exist_ok=True)
    with AppServer() as srv:
        envv = {**os.environ, "EMBR_URL": srv.url, "EMBR_CHROMIUM": chromium() or "", "EMBR_E2E_OUT": str(out), "PLAYWRIGHT_JSON_OUTPUT_NAME": str(out / "report.json")}
        if screens:
            envv["EMBR_SCREENS"] = str(screens)
        cmd = [node(), "node_modules/@playwright/test/cli.js", "test", "--reporter=json", *(["--grep", grep] if grep else [])]
        r = subprocess.run(cmd, cwd=WEB, env=envv, capture_output=True, text=True, timeout=1500)
    if not (out / "report.json").exists():
        raise RuntimeError(f"Playwright did not run:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    rep = json.loads((out / "report.json").read_text())
    tests: dict[str, dict] = {}

    def walk(suite):
        for sp in suite.get("specs", []):
            res = sp["tests"][0]["results"][-1]
            tests[sp["title"]] = {"ok": sp["ok"] and res["status"] == "passed", "status": res["status"],
                                  "error": "\n".join(e.get("message", "") for e in res.get("errors", []))[:3000]}
        for q in suite.get("suites", []):
            walk(q)
    for q in rep["suites"]:
        walk(q)
    measured = {p.stem: json.loads(p.read_text()) for p in out.glob("m_*.json")}
    return {"tests": tests, "measured": {k[2:]: v for k, v in measured.items()}, "errors": [e.get("message") for e in rep.get("errors", [])]}


def frontend(run: dict) -> dict:
    """The gate numbers of G_frontend from one e2e run."""
    t, m = run["tests"], run["measured"]
    ok = lambda key: any(v["ok"] for k, v in t.items() if key in k)  # noqa: E731
    return {"e2e_passed": sum(v["ok"] for v in t.values()), "displayed_values_from_backend": ok("every number") and ok("equals the backend"),
            "fixture_mode_labelled": ok("never shows sample data"), "fps_p50": m.get("fps", {}).get("fps_p50"),
            "details": {"e2e_total": len(t), "e2e_failed": [k for k, v in t.items() if not v["ok"]], "fps": m.get("fps"), "scan": m.get("scan"), "estop": m.get("estop"),
                        "fixture_mode_basis": "The app has no fixture mode. The test checks that without a backend it shows no value and says 'No backend', "
                                              "and that recordings carry the label 'Recording'."}}


# ---- files --------------------------------------------------------------------------------------------
def write(gate: str, metrics: dict) -> Path:
    import mujoco

    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "embr_twin", "embr_autonomy"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    p = EVIDENCE / gate / "metrics.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {**{k: v for k, v in metrics.items() if k != "ids"},
            "provenance": {"generated_by": "embr_twin.checks.api_metrics", "commit": head, "uncommitted_changes": bool(dirty), "python": platform.python_version(),
                           "mujoco": mujoco.__version__, "platform": platform.platform(), "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "note": "measured on a simulation with assumed parameters on this machine, which also ran other jobs; not a measurement of the physical rover"}}
    p.write_text(json.dumps(body, indent=2, allow_nan=False) + "\n")
    return p


def browser(gates) -> dict | None:
    """The browser run that these gates need, if any."""
    if not {"G_manual_override", "G_frontend"} & set(gates):
        return None
    return e2e(Path(tempfile.mkdtemp(prefix="embr-e2e-")), None if "G_frontend" in gates else "@manual",
               EVIDENCE / "G_frontend" / "screens" if "G_frontend" in gates else None)


def measure(gate: str, run: dict | None = None) -> dict:
    """The numbers of one gate, measured now. `run`: a browser run to share between gates."""
    if gate == "G_frame_parity":
        return frame_parity()
    run = run or browser([gate])
    if gate == "G_frontend":
        return frontend(run)
    with AppServer() as srv:
        m = {"G_api": api, "G_manual_override": manual_override, "G_replay_compare": replay_compare}[gate](srv)
    if gate == "G_manual_override":
        m["estop_from_ui_ok"] = any("space" in k and v["ok"] for k, v in run["tests"].items())
        m["details"]["estop_in_browser"] = run["measured"].get("estop")
    return {k: v for k, v in m.items() if k != "ids"}


def main(argv=None) -> int:
    gates = (argv if argv is not None else sys.argv[1:]) or list(GATES)
    run = browser(gates)
    for g in gates:
        m = measure(g, run)
        print(write(g, m), json.dumps({k: v for k, v in m.items() if k != "details"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
