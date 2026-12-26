"""Mission-control backend: FastAPI on 127.0.0.1 (contract: embr_harness/knowledge/13_BACKEND_API.md).

    python -m embr_twin.api.app [--port 8770]
    python -m embr_twin.api.app --export-schema embr_autonomy/twin/web/src/api/schema.json

One process serves the API, the live stream and the built dashboard. The standard-library server in
api/server.py stays available for scripts; both use SimRunner, the one command authority and the one
safety supervisor. The server only listens on the loopback interface, refuses other Host names and
refuses browser requests that come from another site.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import json
import platform
import secrets
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import mujoco
import numpy as np
from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from embr_twin.api import corridor, gates, published, recording, rover_model
from embr_twin.api.envelope import env
from embr_twin.api.jobs import JobManager, campaign_view
from embr_twin.api.models import (SCHEMA_VERSION, CampaignRequest, ClientMessage, ControlRequest, CoverageMessage, DebugTruthMessage,
                                  EpisodeRequest, EventsMessage, Scenario, ScenarioSpec, SessionInfo, SessionRequest, StateMessage)
from embr_twin.api.scenarios import PATCH_HALF, ScenarioError, ScenarioStore, World, dem, prior_parameters, terrain_ids
from embr_twin.api.server import clean
from embr_twin.api.session import STREAM_HZ, SessionManager
from embr_twin.control.authority import CommandRefused
from embr_twin.rover.config import RoverConfig
from embr_twin.scene.priors import ScenePrior

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "embr_autonomy" / "twin" / "web"
SCHEMA_FILE = WEB / "src" / "api" / "schema.json"
HOST = "127.0.0.1"
LOCAL_NAMES = ("127.0.0.1", "localhost")
SOURCE_PROVENANCE = {"PHYSICAL_MEASUREMENT": "MEASURED", "CAD_DERIVED": "SOURCE", "MANUFACTURER_SPEC": "SOURCE",
                     "TEAM_DOCUMENTATION": "SOURCE", "INFERRED": "COMPUTED", "PROVISIONAL_ASSUMPTION": "ILLUSTRATIVE", "UNKNOWN": "UNKNOWN"}


def commit() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() or None


class CleanJSON(JSONResponse):
    """No NaN and no infinity ever leaves the backend; unknown is null."""

    def render(self, content) -> bytes:
        return json.dumps(clean(content), allow_nan=False, separators=(",", ":")).encode()


class LocalOnly:
    """Refuse foreign Host headers (DNS rebinding) and foreign browser origins (cross-site requests)."""

    def __init__(self, app, allow_origins: tuple[str, ...] = ()) -> None:
        self.app, self.allow = app, allow_origins

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            h = {k.decode("latin1"): v.decode("latin1") for k, v in scope["headers"]}
            host, origin = h.get("host", ""), h.get("origin")
            ok = _hostname(host) in LOCAL_NAMES
            if ok and origin is not None and origin not in self.allow:
                ok = origin == f"http://{host}"
            if ok and scope["type"] == "http" and h.get("sec-fetch-site") == "cross-site" and scope["method"] not in ("GET", "HEAD"):
                ok = False
            if not ok:
                if scope["type"] == "websocket":
                    await receive()
                    return await send({"type": "websocket.close", "code": 1008})
                return await CleanJSON({"error": "this server only answers requests from this computer"}, 403)(scope, receive, send)
        return await self.app(scope, receive, send)


def _hostname(host: str) -> str | None:
    try:
        return urlsplit(f"//{host}").hostname
    except ValueError:
        return None


# ---- terrain ----------------------------------------------------------------------------------------
def _manifest(tid: str, h: np.ndarray, spacing: float, west: float, north: float, h0: float, dataset: str, processing: list[str],
              url: str) -> dict:
    m = dem(dataset).manifest
    src = m["source"]
    return {"id": tid, "version": 1, "provenance": "SOURCE", "source": f"terrain manifest {dataset}", "dataset": dataset,
            "frame": {"crs": m["grid"]["crs"], "vertical_datum": src.get("vertical_datum", "UNKNOWN"),
                      "E0": west + spacing * (h.shape[1] - 1) / 2, "N0": north - spacing * (h.shape[0] - 1) / 2, "H0": h0},
            "grid": {"west_center_E": west, "north_center_N": north, "dx": spacing, "dy": spacing, "nrow": h.shape[0], "ncol": h.shape[1],
                     "row_order": "north_up"},
            "heights_file": url, "heights_format": "float32 little-endian, row by row, metres above H0",
            "heights_sha256": hashlib.sha256(h.tobytes()).hexdigest(),
            "range_m": [float(h.min()), float(h.max())],
            "sources": [{"name": src["name"], "url": src["url"], "licence": src["licence"], "attribution": src["attribution"],
                         "sha256": src.get("tile_sha256") or src.get("whole_file_sha256"),
                         "acquired": (src.get("file") or {}).get("acquired"), "resolution_m": m["grid"]["spacing_m"]}],
            "waypoints": [{"name": k, "E": v["E"], "N": v["N"], "status": m["waypoint_status"]} for k, v in m["waypoints"].items()],
            "aoi_status": m["aoi_status"], "processing": processing}


def create_app(allow_origins: tuple[str, ...] = (), serve_web: bool = True) -> FastAPI:
    head = commit()
    sessions, jobs, store = SessionManager(head), JobManager(), ScenarioStore()

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        yield
        await run_in_threadpool(sessions.close_all)
        await run_in_threadpool(jobs.close)

    app = FastAPI(title="EMBR mission control", version=str(SCHEMA_VERSION), lifespan=lifespan, default_response_class=CleanJSON,
                  docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    app.state.sessions, app.state.jobs, app.state.store = sessions, jobs, store
    app.add_middleware(LocalOnly, allow_origins=allow_origins)

    @app.exception_handler(CommandRefused)
    async def _refused(_r, e):
        return CleanJSON({"error": str(e)}, e.status)

    @app.exception_handler(KeyError)
    async def _missing(_r, e):
        return CleanJSON({"error": str(e.args[0]) if e.args else "not found"}, 404)

    @app.exception_handler(ScenarioError)
    async def _scenario(_r, e):
        return CleanJSON({"error": str(e)}, 422)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_r, e):
        items = [{"where": ".".join(str(p) for p in q["loc"] if p != "body"), "problem": q["msg"]} for q in e.errors()]
        return CleanJSON({"error": "; ".join(f"{i['where']}: {i['problem']}" if i["where"] else i["problem"] for i in items), "items": items}, 422)

    # ---- facts ------------------------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict:
        reg = ROOT / "embr_harness" / "spec" / "parameter_registry.seed.json"
        r = gates.registry()
        return {"ok": True, "schema_version": SCHEMA_VERSION, "commit": head, "mujoco": mujoco.__version__, "python": platform.python_version(),
                "simulation_only": True, "registry": {"id": r["registry_id"], "sha256": hashlib.sha256(reg.read_bytes()).hexdigest(),
                                                      "calibration_state": r["calibration_state"],
                                                      "parameters": env(len(r["parameters"]), "count", "SOURCE", "parameter registry"),
                                                      "unknown": env(sum(p["value_si"] is None for p in r["parameters"]), "count", "SOURCE",
                                                                     "parameter registry")},
                "terrains": [{"id": k, "sha256": dem(k).manifest["npz_sha256"], "status": dem(k).manifest["status"]} for k in terrain_ids()],
                "sessions": list(sessions.sessions)}

    @app.get("/api/worlds")
    def worlds() -> dict:
        """What a scenario can be built from."""
        out = []
        for name in ScenePrior.names():
            spec = ScenePrior.load(name).spec
            out.append({"name": name, "status": spec["status"], "summary": spec["summary"], "terrain_id": spec.get("terrain", "cop30"),
                        "parameters": [{"name": k, "distribution": v["dist"], "provenance": "ILLUSTRATIVE", "source": v.get("basis", "ASSUMED"),
                                        "estimate_by": v.get("estimate_by"),
                                        "numbers": {q: x for q, x in v.items() if isinstance(x, (int, float))}}
                                       for k, v in prior_parameters(spec).items()]})
        return {"terrains": [terrain_manifest(k, 1) for k in terrain_ids()], "priors": out,
                "rovers": [{"name": p, "notes": RoverConfig.load(p).notes} for p in RoverConfig.presets()],
                "controllers": {t: gates.controllers(t) for t in ("drive", "search")},
                "patch_half_size": env(PATCH_HALF, "m", "SOURCE", "EnvConfig.patch_half")}

    @app.get("/api/forecasts")
    def forecast_list() -> list[dict]:
        """Finished scenario forecasts (docs/forecasts), newest first."""
        return published.forecasts()

    @app.get("/api/forecasts/{name}/risk")
    def forecast_risk(name: str, scenario: str = "nominal") -> dict:
        """Share of failed drives by place, in the terrain's own coordinates."""
        return published.risk(name, scenario)

    @app.get("/api/forecasts/{name}/routes")
    def forecast_routes(name: str) -> dict:
        """The routes of a route study next to each other."""
        return published.routes(name)

    @app.get("/api/corridors")
    def corridor_list() -> list[dict]:
        """Drives along the whole trail, one entry per day."""
        return corridor.listing()

    @app.get("/api/corridors/{name}/{scenario}/{day}")
    def corridor_day(name: str, scenario: str, day: int) -> dict:
        return corridor.day(name, scenario, day)

    @app.get("/api/trails/{site}")
    def trails(site: str) -> dict:
        try:
            return published.trails(site)
        except FileNotFoundError:
            raise KeyError(f"no trails for {site!r}") from None

    @app.get("/api/registry")
    def registry() -> dict:
        r = gates.registry()
        out = []
        for p in r["parameters"]:
            v, prov = p["value_si"], SOURCE_PROVENANCE[p["source_kind"]]
            numeric = (isinstance(v, (int, float)) and not isinstance(v, bool)) or (
                isinstance(v, list) and all(isinstance(q, (int, float)) for q in v))
            text = None if numeric or v is None else v if isinstance(v, str) else json.dumps(v)
            out.append({"id": p["id"], "value": env(v if numeric else None, p["unit_si"], prov if numeric else "UNKNOWN" if prov == "UNKNOWN" or v is None
                                                    else "UNAVAILABLE", p["source_ref"] or p["source_kind"]),
                        "text": text, "source_kind": p["source_kind"], "confidence": p["confidence"], "calibration_status": p["calibration_status"],
                        "uncertainty": json.dumps(p["uncertainty_si"]) if p.get("uncertainty_si") else None,
                        "note": p["provenance_note"], "used_by": p["used_by"]})
        return {"registry_id": r["registry_id"], "calibration_state": r["calibration_state"], "parameters": out}

    @app.get("/api/rovers/{preset}/model")
    def rover(preset: str) -> dict:
        return rover_model.describe(preset)

    @app.get("/api/rovers/{preset}/mesh")
    def rover_mesh(preset: str, cell_mm: int = Query(0, ge=0, le=50)) -> Response:
        return Response(rover_model.mesh_bytes(preset, cell_mm / 1000.0), media_type="application/octet-stream",
                        headers={"Cache-Control": "no-cache"})

    # ---- terrain ------------------------------------------------------------------------------------
    def _terrain(tid: str, stride: int, layer: str) -> tuple[np.ndarray, dict]:
        url = f"/api/terrain/{tid}/heights?stride={stride}&layer={layer}"
        if tid in terrain_ids():
            d = dem(tid)
            h = np.ascontiguousarray(d.heights[::stride, ::stride] - d.manifest["stats_m"]["min"], dtype=np.float32)
            return h, _manifest(tid, h, d.grid.dx * stride, d.grid.west_center_E, d.grid.north_center_N, d.manifest["stats_m"]["min"], tid,
                                [d.manifest["grid"]["resampling"] + " resampling to the grid"] + ([f"every {stride}th post"] if stride > 1 else []), url)
        if stride != 1:
            raise ScenarioError("a patch is always served at full resolution")
        kind, _, rid = tid.partition("-")
        if kind == "session":
            s = sessions.get(rid)
            with s.lock:
                b = s.env.belief
                h = s.heights() if layer == "physics" else b.heights_local.astype(np.float32)
                name = s.scenario.terrain_id
                note = (f"bilinear patch of {name}", f"plus the sampled height error of {s.world.prior_name}, seed {s.seed}") \
                    if layer == "physics" else (f"bilinear patch of {name}: the map the rover was given",)
                return h, _manifest(tid, h, b.spacing, b.centre_E - b.half_size, b.centre_N + b.half_size, b.H0, name, list(note), url)
        if kind == "replay":
            meta = recording.load_meta(rid)
            h, w = recording.load_heights(rid), json.loads((recording.replay_path(rid) / "world.json").read_text())
            p, sp = w["patch"], w["patch"]["spacing"]
            return h, _manifest(tid, h, sp, p["west_E"], p["north_N"], p["H0"], meta["scenario_record"]["terrain_id"],
                                ["heightfield recorded with the episode"], url)
        raise KeyError(f"no terrain {tid!r}")

    @app.get("/api/terrain/{tid}/manifest")
    def terrain_manifest(tid: str, stride: int = Query(1, ge=1, le=64), layer: str = Query("physics", pattern="^(physics|prior)$")) -> dict:
        return _terrain(tid, stride, layer)[1]

    @app.get("/api/terrain/{tid}/heights")
    def terrain_heights(tid: str, stride: int = Query(1, ge=1, le=64), layer: str = Query("physics", pattern="^(physics|prior)$")) -> Response:
        h, m = _terrain(tid, stride, layer)
        return Response(h.astype("<f4").tobytes(), media_type="application/octet-stream",
                        headers={"X-Grid-Rows": str(h.shape[0]), "X-Grid-Cols": str(h.shape[1]), "X-Heights-Sha256": m["heights_sha256"],
                                 "Cache-Control": "no-cache"})

    @app.get("/api/terrain/{tid}/patch")
    def terrain_patch(tid: str, E: float, N: float) -> dict:
        """The prior map around a point, for placing things in the scenario lab."""
        if tid not in terrain_ids():
            raise KeyError(f"no terrain {tid!r}")
        try:
            p = dem(tid).patch(E, N, PATCH_HALF, 0.5)
        except ValueError as e:
            raise ScenarioError(str(e)) from None
        return {"provenance": "SOURCE", "source": f"terrain {tid}", "spacing_m": p.spacing, "half_size_m": p.half_size, "H0": p.H0,
                "nrow": p.heights_local.shape[0], "ncol": p.heights_local.shape[1], "heights": np.round(p.heights_local, 3).ravel().tolist(),
                "max_slope": env(p.max_slope_deg(), "deg", "COMPUTED", f"terrain {tid}")}

    # ---- scenarios ------------------------------------------------------------------------------------
    @app.get("/api/scenarios")
    def scenario_list() -> list[Scenario]:
        return store.list()

    @app.post("/api/scenarios", status_code=201)
    def scenario_create(spec: ScenarioSpec) -> Scenario:
        return store.create(spec)

    @app.post("/api/scenarios/validate")
    def scenario_validate(spec: ScenarioSpec) -> dict:
        from embr_twin.api.scenarios import validate

        try:
            validate(spec)
        except ScenarioError as e:
            return {"ok": False, "problem": str(e)}
        return {"ok": True, "problem": None}

    @app.get("/api/scenarios/{sid}")
    def scenario_get(sid: str, version: int | None = None) -> Scenario:
        return store.get(sid, version)

    # ---- sessions -------------------------------------------------------------------------------------
    @app.get("/api/sessions")
    def session_list() -> list[SessionInfo]:
        return [s.info() for s in list(sessions.sessions.values())]

    @app.post("/api/sessions", status_code=201)
    def session_create(q: SessionRequest) -> SessionInfo:
        return sessions.create(store.get(q.scenario, q.scenario_version), q.seed, q.controller, q.speed).info()

    @app.get("/api/sessions/{sid}")
    def session_get(sid: str) -> SessionInfo:
        return sessions.get(sid).info()

    @app.get("/api/sessions/{sid}/state")
    def session_state(sid: str) -> StateMessage:
        return sessions.get(sid).state_message()

    @app.get("/api/sessions/{sid}/world")
    def session_world(sid: str) -> dict:
        s = sessions.get(sid)
        with s.lock:
            return s.world_view()

    @app.get("/api/sessions/{sid}/debrief")
    def session_debrief(sid: str) -> dict:
        s = sessions.get(sid)
        return {"finished": s.judged is not None, "result": s.judged, "replay_id": s.replay_id}

    @app.get("/api/sessions/{sid}/controllers")
    def session_controllers(sid: str) -> list[dict]:
        return gates.controllers(sessions.get(sid).scenario.task)

    @app.post("/api/sessions/{sid}/control")
    def session_control(sid: str, q: ControlRequest) -> dict:
        s = sessions.get(sid)
        g = s.choose(q.mode)
        if q.speed is not None:
            s.set_speed(q.speed)
        return {"ok": True, "generation": g, **s.control.snapshot(), "controller": s.controller}

    @app.post("/api/sessions/{sid}/speed")
    def session_speed(sid: str, speed: float = Query(ge=0.25, le=8)) -> dict:
        s = sessions.get(sid)
        s.set_speed(speed)
        return {"ok": True, "speed": env(s.speed, "x", "COMPUTED", "requested simulation speed")}

    @app.post("/api/sessions/{sid}/estop")
    def session_estop(sid: str) -> dict:
        s = sessions.get(sid)
        s.set_estop(True)
        return {"ok": True, **s.control.snapshot()}

    @app.post("/api/sessions/{sid}/reset_estop")
    def session_reset_estop(sid: str) -> dict:
        s = sessions.get(sid)
        if not s.control.estop:
            raise CommandRefused("the e-stop is not latched")
        s.set_estop(False)
        return {"ok": True, **s.control.snapshot()}

    @app.post("/api/sessions/{sid}/rearm")
    def session_rearm(sid: str) -> dict:
        s = sessions.get(sid)
        if not s.rearm():
            raise CommandRefused(f"cannot re-arm: {s.env.supervisor.fault} persists")
        return {"ok": True, **s.control.snapshot()}

    @app.post("/api/sessions/{sid}/reset")
    def session_reset(sid: str) -> dict:
        """The same world again, from the start. The rover holds until a controller is chosen."""
        return sessions.get(sid).reset()

    @app.post("/api/sessions/{sid}/replay", status_code=201)
    def session_save(sid: str) -> dict:
        return {"replay_id": sessions.get(sid).save_replay()}

    @app.delete("/api/sessions/{sid}")
    def session_close(sid: str) -> dict:
        sessions.close(sid)
        return {"ok": True}

    # ---- campaigns, episodes, replays ----------------------------------------------------------------------
    def _spec(q) -> dict:
        s = store.get(q.scenario, q.scenario_version)
        for c in q.controllers if isinstance(q, CampaignRequest) else [q.controller]:
            why = gates.refusal(c, s.task)
            if why:
                raise CommandRefused(why)
        return {**q.model_dump(), "scenario_version": s.version, "scenario_record": s.model_dump(), "prior": World.of(s).prior_name, "commit": head}

    @app.post("/api/campaigns", status_code=202)
    def campaign_create(q: CampaignRequest) -> dict:
        return {"id": jobs.submit("campaign", _spec(q))}

    @app.get("/api/campaigns")
    def campaign_list() -> list[dict]:
        return [campaign_view(j, jobs.dir(j["id"])) for j in jobs.list("campaign")]

    @app.get("/api/campaigns/{jid}")
    def campaign_get(jid: str) -> dict:
        j = jobs.status(jid)
        if j["kind"] != "campaign":
            raise KeyError(f"no campaign {jid!r}")
        return campaign_view(j, jobs.dir(jid))

    @app.post("/api/campaigns/{jid}/cancel")
    def campaign_cancel(jid: str) -> dict:
        j = jobs.cancel(jid)
        return {"id": jid, "state": j["state"]}

    @app.get("/api/jobs/{jid}")
    def job_get(jid: str) -> dict:
        return {k: v for k, v in jobs.status(jid).items() if k in ("id", "kind", "state", "message", "progress_s", "replay_id", "result")}

    @app.post("/api/jobs/{jid}/cancel")
    def job_cancel(jid: str) -> dict:
        return {"id": jid, "state": jobs.cancel(jid)["state"]}

    @app.post("/api/replays", status_code=202)
    def replay_create(q: EpisodeRequest) -> dict:
        """Run one episode in the background, faster than real time, and record it."""
        return {"job_id": jobs.submit("episode", _spec(q))}

    def _brief(m: dict) -> dict:
        keep = ("id", "scenario", "scenario_version", "title", "task", "rover", "seed", "controller", "duration", "result", "world_sha256", "commit",
                "created_utc", "live")
        v = recording.replay_path(m["id"]) / "verify.json"
        return {**{k: m[k] for k in keep}, "verified_exact": json.loads(v.read_text())["exact"] if v.exists() else None}

    @app.get("/api/replays")
    def replay_list() -> list[dict]:
        return [_brief(m) for m in recording.list_meta()]

    @app.get("/api/replays/compare")
    def replay_compare(a: str, b: str) -> dict:
        return recording.compare(a, b)

    @app.get("/api/replays/{rid}")
    def replay_get(rid: str) -> dict:
        m = recording.load_meta(rid)
        return {**_brief(m), "events": m["events"], "terrain_id": f"replay-{rid}"}

    @app.get("/api/replays/{rid}/series")
    def replay_series(rid: str, hz: float = Query(10.0, gt=0, le=50)) -> dict:
        return recording.series(rid, hz)

    @app.get("/api/replays/{rid}/download")
    def replay_download(rid: str, format: str = Query("zip", pattern="^(csv|json|zip)$")) -> Response:
        """The whole recording as a file, at full rate, with the unit and origin of every column."""
        body, media = recording.export(rid, format)
        return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{rid}.{format}"', "Cache-Control": "no-cache"})

    @app.get("/api/replays/{rid}/world")
    def replay_world(rid: str) -> dict:
        return json.loads((recording.replay_path(rid) / "world.json").read_text())

    @app.post("/api/replays/{rid}/verify", status_code=202)
    def replay_verify(rid: str) -> dict:
        """Run the recorded commands again through physics and measure the largest pose difference."""
        recording.replay_path(rid)
        return {"job_id": jobs.submit("verify", {"replay_id": rid})}

    # ---- live stream -------------------------------------------------------------------------------------
    @app.websocket("/ws/sessions/{sid}")
    async def stream(ws: WebSocket, sid: str) -> None:
        await ws.accept()
        try:
            s = sessions.get(sid)
        except KeyError as e:
            await ws.send_json({"type": "error", "schema_version": SCHEMA_VERSION, "ref": None, "status": 404, "reason": str(e.args[0])})
            return await ws.close(4404)
        client, truth, out = secrets.token_hex(4), {"on": False}, asyncio.Lock()

        async def send(msg: dict) -> None:
            async with out:
                await ws.send_text(json.dumps(clean(msg), allow_nan=False, separators=(",", ":")))

        async def pump() -> None:
            last_seq, last_event, last_cov, last_truth, n = -1, 0, None, 0.0, 0
            loop, due = asyncio.get_running_loop(), asyncio.get_running_loop().time()
            while sid in sessions.sessions:
                m = s.message
                if len(s.events) < last_event:
                    last_event = 0
                if m is not None and m["seq"] != last_seq:
                    last_seq = m["seq"]
                    await send(m)
                if len(s.events) > last_event:
                    items = s.events[last_event:]
                    last_event += len(items)
                    await send({"type": "events", "schema_version": SCHEMA_VERSION, "items": items})
                if n % 15 == 0:
                    c = s.coverage_message()
                    if c is not None and c["seen"] != last_cov:
                        last_cov = c["seen"]
                        await send(c)
                if truth["on"] and loop.time() - last_truth > 0.2:
                    last_truth = loop.time()
                    await send(await run_in_threadpool(s.truth_message))
                n += 1
                due = max(due + 1.0 / STREAM_HZ, loop.time())
                await asyncio.sleep(due - loop.time())
            await ws.close(1000, "session closed")

        async def listen() -> None:
            while True:
                ref = None
                try:
                    raw = await ws.receive_text()
                    if len(raw) > 2000:
                        raise ValueError("message too long")
                    body = json.loads(raw)
                    ref = body.get("seq") if isinstance(body, dict) else None
                    q = ClientMessage(message=body).message
                    if q.type == "teleop":
                        await run_in_threadpool(s.teleop, client, q.left, q.right, q.seq, q.generation)
                    elif q.type == "estop":
                        await run_in_threadpool(s.set_estop, True)
                    elif q.type in ("pause", "resume"):
                        await run_in_threadpool(s.pause, q.type == "pause")
                    elif q.type == "step":
                        await run_in_threadpool(s.step_once)
                    else:
                        truth["on"] = q.on
                except CommandRefused as e:
                    await send({"type": "error", "schema_version": SCHEMA_VERSION, "ref": ref, "status": e.status, "reason": str(e)})
                except (ValidationError, ValueError) as e:
                    why = "; ".join(q["msg"] for q in e.errors()[:3]) if isinstance(e, ValidationError) else str(e)
                    await send({"type": "error", "schema_version": SCHEMA_VERSION, "ref": ref if isinstance(ref, int) else None, "status": 400,
                                "reason": f"bad message: {why}"})

        tasks = [asyncio.create_task(pump()), asyncio.create_task(listen())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                    t.result()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await run_in_threadpool(s.client_gone, client)

    # The stream's message types belong to the contract too, so the frontend types come from one place.
    @app.get("/api/contract/messages", include_in_schema=True)
    def message_types() -> StateMessage | EventsMessage | CoverageMessage | DebugTruthMessage | None:
        """Never holds data; it only puts the WebSocket message models into the OpenAPI schema."""
        return None

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    def no_such(rest: str) -> dict:
        raise KeyError(f"no endpoint /api/{rest}")

    if serve_web:
        dist = (WEB / "dist").resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def web(path: str, request: Request) -> Response:
            f = (dist / path).resolve()
            if path and f.is_file() and dist in f.parents:
                return FileResponse(f, headers={"Cache-Control": "no-cache" if not path.startswith("assets/") else "max-age=31536000, immutable"})
            index = dist / "index.html"
            if not index.exists():
                return CleanJSON({"error": "the dashboard is not built; run `npm ci && npm run build` in embr_autonomy/twin/web, or ./run_demo.sh"}, 503)
            if "." in path.rsplit("/", 1)[-1]:
                raise KeyError(f"no file {path}")
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def schema() -> str:
    return json.dumps(create_app(serve_web=False).openapi(), indent=1, sort_keys=True) + "\n"


def main(argv=None) -> int:
    import uvicorn

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8770, help="0 picks a free port")
    ap.add_argument("--allow-origin", action="append", default=[], help="extra browser origin for the Vite dev server, e.g. http://localhost:5173")
    ap.add_argument("--export-schema", type=Path, help="write the OpenAPI schema and exit")
    a = ap.parse_args(argv)
    if a.export_schema:
        a.export_schema.parent.mkdir(parents=True, exist_ok=True)
        a.export_schema.write_text(schema())
        return 0
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((HOST, a.port))  # loopback only; there is no option to change it
    print(f"[embr] mission control: http://{HOST}:{sock.getsockname()[1]}", flush=True)
    server = uvicorn.Server(uvicorn.Config(create_app(tuple(a.allow_origin)), log_level="warning", ws_max_size=4096, timeout_graceful_shutdown=3))
    server.run(sockets=[sock])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
