"""Local backend API for the twin (requirement P12 / gate `api`). Standard library only.

    python -m embr_twin.api.server --port 8765 [--policy baseline] [--rover ...] [--prior ...]

Endpoints (JSON):
  GET  /health                 liveness, versions
  GET  /state                  sim time, mode, e-stop, truth pose (labelled TRUTH, for display
                               and evaluation only), estimated pose, IMU attitude, lidar,
                               last command, safety interventions, outcome
  GET  /scene                  goal, patch centre, sampled scene summary and object lists
  GET  /terrain?stride=4       true heights of the current patch (row 0 north) + spacing
  POST /reset   {"seed": 1, "mode": "hold"?, "centre": [E, N]?, "goal": [x, y]?}
  POST /mode    {"mode": "auto" | "manual" | "hold"}
  POST /command {"vx": 0.2, "wz": 0.0, "generation": 3}   manual mode; -1..1 of the rover limits.
                Expires after 0.3 s, so a client repeats it at 5 Hz or more while a key is held.
                `generation` is optional; one that is out of date is refused.
  POST /estop   {"on": true}               latches; {"on": false} releases into hold, never into motion
  POST /rearm   {}                         clear a latched safety fault if the sensors are valid again
All commands go through control/authority.py and rl/safety.py, the same path the viewer uses.
Bad input is refused with 400 before it reaches the simulation. Numbers that are not finite are null.
Every value comes from the running MuJoCo simulation; nothing is invented by the API.
"""
from __future__ import annotations

import argparse
import json
import math
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np

from embr_twin import defaults
from embr_twin.control.authority import CommandRefused


SCHEMA_VERSION = 1


class SimRunner:
    """Owns the environment and is its only writer. Steps it in real time on one thread.

    `control` is the single authority for motion (audit P0-03). After an episode ends the physics
    keeps running with zero demand, but the finished episode is never stepped again."""

    def __init__(self, policy: str = "planner", rover: str = defaults.ROVER, prior: str | None = defaults.PRIOR,
                 speed: float = 1.0, mode: str = "auto", env=None) -> None:
        from embr_twin.control.authority import CommandAuthority
        from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
        from embr_twin.rl.evaluate import load_policy

        self.env = env or QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior, max_episode_s=600.0))
        self.policy, self.policy_name = load_policy(policy) if isinstance(policy, str) else policy, str(policy)
        self.lock = threading.RLock()
        self.speed = speed
        self.control = CommandAuthority()
        self.last_decision = None
        self.reset(seed=0, mode=mode)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.error: str | None = None

    def start(self) -> "SimRunner":
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)

    def sim_time(self) -> float:
        return float(self.env._sens.sim_time)

    def tick(self) -> None:
        """One action period: decide who commands, then move the simulation."""
        from embr_twin.autonomy.view import choose_action

        with self.lock:
            d = self.control.decide(self.sim_time(), lambda: choose_action(self.policy, self.env, self.obs))
            self.last_decision = d
            if d.source in ("terminal", "estop") or self.env.over:
                self.obs = self.env.coast(hold=d.source != "estop")
            else:
                self.assisted |= d.source == "manual"
                self.obs, _, term, trunc, self.last_info = self.env.step((d.vx, d.wz), source=d.source)
                if term or trunc:
                    self.last_info = {**self.last_info, "episode_over": True}
                    self.control.end_episode(self.last_info["outcome"])
                elif self.env.supervisor.fault and self.control.mode != "hold":
                    self.control.set_mode("hold")  # motion needs a re-arm and a new mode request

    def _loop(self) -> None:
        period = self.env.cfg.action_period_s
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 - a dead loop must be visible, not silent
                self.error = f"{type(e).__name__}: {e}"
                self.control.set_estop(True)
                raise
            self._stop.wait(max(0.0, period / self.speed - (time.monotonic() - t0)))

    def command(self, vx, wz, generation=None) -> tuple[float, float]:
        with self.lock:
            if self.env.supervisor.fault:
                raise CommandRefused(f"safety fault: {self.env.supervisor.fault}")
            return self.control.submit(vx, wz, self.sim_time(), generation)

    def set_mode(self, mode: str) -> int:
        with self.lock:
            if mode != "hold" and self.env.supervisor.fault:
                raise CommandRefused(f"safety fault: {self.env.supervisor.fault}; re-arm first")
            return self.control.set_mode(mode)

    def set_estop(self, on: bool) -> None:
        self.control.set_estop(on)  # no lock: must not wait for a physics step to finish
        with self.lock:
            pass

    def rearm(self) -> bool:
        from embr_twin.rl.safety import SafetyInput

        with self.lock:
            return self.env.supervisor.rearm(SafetyInput.from_sensors(self.env._sens))

    # ---- views ------------------------------------------------------------------------------
    def state(self) -> dict:
        with self.lock:
            gt, sens = self.env._tsim.sim.snapshot()
            ex, ey, eyaw = self.env.estimated_pose()
            info, d = self.last_info, self.last_decision
            return {
                "sim_time": float(gt.sim_time), **self.control.snapshot(), "policy": self.policy_name,
                "command_source": d.source if d else None, "command_reason": d.reason if d else None,
                "runner_error": self.error, "safety_fault": self.env.supervisor.fault,
                "safety_reason": self.env.supervisor.reason, "start": self.env.start.to_dict(),
                "truth_pose_LABEL": "TRUTH - display/evaluation only, never fed to autonomy",
                "truth_pose": {"x": gt.root_pos[0], "y": gt.root_pos[1], "z": gt.root_pos[2], "yaw": gt.yaw,
                               "roll": gt.roll, "pitch": gt.pitch},
                "estimated_pose": {"x": ex, "y": ey, "yaw": eyaw},
                "imu_quat_wxyz": list(sens.imu_quat_wxyz),
                "lidar": {"fault": self.env.lidar_fault(), "ranges": list(sens.lidar_ranges), "angles": list(sens.lidar_angles),
                          "max_range": sens.lidar_max_range},
                "thermal_c": list(sens.thermal_c),
                "last_action": [d.vx, d.wz] if d else [0.0, 0.0],
                "applied_m_s_rad_s": list(self.env.last_applied), "true_speed_m_s_LABEL_TRUTH": gt.actual_vx_body,
                "distance_to_goal": info.get("distance"), "outcome": info.get("outcome"),
                "assisted": self.assisted,
                "safety_interventions": info.get("safety_interventions", 0),
                "obstacle_contacts": info.get("obstacle_contacts", []),
                "odometry_error_m": info.get("odometry_error_m"),
            }

    def scene(self) -> dict:
        with self.lock:
            sc, p = self.env.scene, self.env.patch
            out = {"goal": self.env.goal.tolist(), "patch_centre_EN": [p.centre_E, p.centre_N],
                   "crs": self.env.dem.manifest["grid"]["crs"], "rover": self.env.rover_config().summary()}
            if sc is not None:
                out.update(summary=sc.summary(), trees=[asdict(t) for t in sc.trees],
                           rocks=[asdict(r) for r in sc.rocks], logs=[asdict(g) for g in sc.logs],
                           hotspots_TRUTH=[asdict(h) for h in sc.hotspots])
            return out

    def terrain(self, stride: int = 4) -> dict:
        with self.lock:
            p = self.env._tsim.patch
            h = p.heights_local[::stride, ::stride]
            return {"spacing_m": p.spacing * stride, "half_size_m": p.half_size, "row0": "north",
                    "heights": np.round(h, 3).tolist()}

    def reset(self, seed: int = 0, centre=None, goal=None, mode: str = "hold") -> dict:
        with self.lock:
            from embr_twin.autonomy.view import start_episode

            opts = {}
            if centre is not None:
                opts["centre"] = tuple(centre)
            if goal is not None:
                opts["goal"] = tuple(goal)
            self.obs, self.reset_info = self.env.reset(seed=int(seed), options=opts)
            self.last_info, self.last_decision, self.assisted = {}, None, False
            start_episode(self.policy)
            self.control.new_episode(mode)
            return {"ok": True, **self.control.snapshot(), "goal": self.env.goal.tolist(), "scene": self.reset_info.get("scene")}


def clean(o):
    """JSON has no NaN or infinity: an unknown number is null."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    return o


def _xy(v, name: str, limit: float) -> tuple[float, float] | None:
    if v is None:
        return None
    if not isinstance(v, (list, tuple)) or len(v) != 2 or any(isinstance(q, bool) or not isinstance(q, (int, float))
                                                              or not math.isfinite(q) or abs(q) > limit for q in v):
        raise ValueError(f"{name} must be two finite numbers within {limit:g}")
    return float(v[0]), float(v[1])


def make_handler(runner: SimRunner):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(clean({"schema_version": SCHEMA_VERSION, **body}), default=float, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/health":
                return self._send(200, {"ok": True})
            if u.path == "/state":
                return self._send(200, runner.state())
            if u.path == "/scene":
                return self._send(200, runner.scene())
            if u.path == "/terrain":
                s = q.get("stride", ["4"])[0]
                if not s.isdigit() or not 1 <= int(s) <= 40:
                    return self._send(400, {"error": "stride must be a whole number from 1 to 40"})
                return self._send(200, runner.terrain(int(s)))
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", "0") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON"})
            if not isinstance(body, dict):
                return self._send(400, {"error": "body must be a JSON object"})
            p = urlparse(self.path).path
            try:
                if p == "/reset":
                    seed, mode = body.get("seed", 0), body.get("mode", "hold")
                    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2 ** 63:
                        return self._send(400, {"error": "seed must be a whole number, 0 or more"})
                    if mode not in ("hold", "auto", "manual"):
                        return self._send(400, {"error": "mode must be hold, auto or manual"})
                    goal = _xy(body.get("goal"), "goal", runner.env.cfg.patch_half - 2.0)
                    return self._send(200, runner.reset(seed, _xy(body.get("centre"), "centre", 1e8), goal, mode))
                if p == "/mode":
                    g = runner.set_mode(body.get("mode"))
                    return self._send(200, {"ok": True, "mode": runner.control.mode, "generation": g})
                if p == "/command":
                    c = runner.command(body.get("vx", 0.0), body.get("wz", 0.0), body.get("generation"))
                    return self._send(200, {"ok": True, "command": list(c), "expires_s": runner.control.ttl})
                if p == "/estop":
                    if not isinstance(body.get("on", True), bool):
                        return self._send(400, {"error": "on must be true or false"})
                    runner.set_estop(body.get("on", True))
                    return self._send(200, {"ok": True, **runner.control.snapshot()})
                if p == "/rearm":
                    ok = runner.rearm()
                    return self._send(200 if ok else 409, {"ok": ok, "safety_fault": runner.env.supervisor.fault})
            except CommandRefused as e:
                return self._send(e.status, {"error": str(e)})
            except (TypeError, ValueError) as e:
                return self._send(400, {"error": f"bad request: {e}"})
            return self._send(404, {"error": "not found"})

    return H


def serve(port: int = 8765, host: str = "127.0.0.1", **runner_kw) -> tuple[ThreadingHTTPServer, SimRunner]:
    runner = SimRunner(**runner_kw).start()
    srv = ThreadingHTTPServer((host, port), make_handler(runner))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, runner


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--policy", default="planner")
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--prior", default=defaults.PRIOR)
    a = ap.parse_args(argv)
    srv, runner = serve(a.port, a.host, policy=a.policy, rover=a.rover,
                        prior=None if a.prior == "none" else a.prior)
    print(f"[embr-api] http://{a.host}:{a.port}  (GET /state /scene /terrain; POST /reset /mode /command /estop /rearm)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    srv.shutdown()
    runner.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
