"""Local backend API for the twin (requirement P12 / gate `api`). Standard library only.

    python -m embr_twin.api.server --port 8765 [--policy baseline] [--rover ...] [--prior ...]

Endpoints (JSON):
  GET  /health                 liveness, versions
  GET  /state                  sim time, mode, e-stop, truth pose (labelled TRUTH, for display
                               and evaluation only), estimated pose, IMU attitude, lidar,
                               last command, safety interventions, outcome
  GET  /scene                  goal, patch centre, sampled scene summary and object lists
  GET  /terrain?stride=4       true heights of the current patch (row 0 north) + spacing
  POST /reset   {"seed": 1, "centre": [E, N]?, "goal": [x, y]?}
  POST /mode    {"mode": "auto" | "manual"}
  POST /command {"vx": 0.2, "wz": 0.0}     (manual mode; -1..1 of the rover limits)
  POST /estop   {"on": true}               latches zero commands until {"on": false}
Every value comes from the running MuJoCo simulation; nothing is invented by the API.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np


class SimRunner:
    """Owns the environment and steps it in real time on a background thread."""

    def __init__(self, policy: str = "baseline", rover: str = "upstream_default", prior: str | None = "quail_ridge_v0",
                 speed: float = 1.0) -> None:
        from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
        from embr_twin.rl.evaluate import load_policy

        self.env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior, max_episode_s=600.0))
        self.policy, self.policy_name = load_policy(policy), policy
        self.lock = threading.Lock()
        self.mode, self.estop, self.speed = "auto", False, speed
        self.manual = np.zeros(2, dtype=np.float32)
        self.last_action = np.zeros(2, dtype=np.float32)
        self.last_info: dict = {}
        self.obs, self.reset_info = self.env.reset(seed=0)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> "SimRunner":
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.thread.join(timeout=5)

    def _loop(self) -> None:
        period = self.env.cfg.action_period_s
        while not self._stop.is_set():
            t0 = time.time()
            with self.lock:
                if self.estop:
                    act = np.zeros(2, dtype=np.float32)
                elif self.mode == "manual":
                    act = self.manual.copy()
                else:
                    act, _ = self.policy.predict(self.obs, deterministic=True)
                self.obs, _, term, trunc, self.last_info = self.env.step(act)
                self.last_action = np.asarray(act, dtype=np.float32)
                if (term or trunc) and self.mode == "auto":
                    self.last_info = {**self.last_info, "episode_over": True}
            time.sleep(max(0.0, period / self.speed - (time.time() - t0)))

    # ---- views ------------------------------------------------------------------------------
    def state(self) -> dict:
        with self.lock:
            gt, sens = self.env._tsim.sim.snapshot()
            ex, ey, eyaw = self.env.estimated_pose()
            info = self.last_info
            return {
                "sim_time": float(gt.sim_time), "mode": self.mode, "estop": self.estop, "policy": self.policy_name,
                "truth_pose_LABEL": "TRUTH - display/evaluation only, never fed to autonomy",
                "truth_pose": {"x": gt.root_pos[0], "y": gt.root_pos[1], "z": gt.root_pos[2], "yaw": gt.yaw,
                               "roll": gt.roll, "pitch": gt.pitch},
                "estimated_pose": {"x": ex, "y": ey, "yaw": eyaw},
                "imu_quat_wxyz": list(sens.imu_quat_wxyz),
                "lidar": {"ranges": list(sens.lidar_ranges), "angles": list(sens.lidar_angles),
                          "max_range": sens.lidar_max_range},
                "thermal_c": list(sens.thermal_c),
                "last_action": self.last_action.tolist(),
                "distance_to_goal": info.get("distance"), "outcome": info.get("outcome"),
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

    def reset(self, seed: int = 0, centre=None, goal=None) -> dict:
        with self.lock:
            opts = {}
            if centre is not None:
                opts["centre"] = tuple(centre)
            if goal is not None:
                opts["goal"] = tuple(goal)
            self.obs, self.reset_info = self.env.reset(seed=int(seed), options=opts)
            self.last_info = {}
            return {"ok": True, "goal": self.env.goal.tolist(), "scene": self.reset_info.get("scene")}


def make_handler(runner: SimRunner):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body, default=float).encode()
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
                return self._send(200, runner.terrain(int(q.get("stride", ["4"])[0])))
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", "0") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON"})
            p = urlparse(self.path).path
            if p == "/reset":
                return self._send(200, runner.reset(body.get("seed", 0), body.get("centre"), body.get("goal")))
            if p == "/mode":
                if body.get("mode") not in ("auto", "manual"):
                    return self._send(400, {"error": "mode must be auto or manual"})
                with runner.lock:
                    runner.mode = body["mode"]
                    runner.manual[:] = 0
                return self._send(200, {"ok": True, "mode": runner.mode})
            if p == "/command":
                if runner.mode != "manual":
                    return self._send(409, {"error": "switch to manual mode first"})
                vx, wz = float(body.get("vx", 0.0)), float(body.get("wz", 0.0))
                with runner.lock:
                    runner.manual[:] = np.clip([vx, wz], -1, 1)
                return self._send(200, {"ok": True, "command": runner.manual.tolist()})
            if p == "/estop":
                with runner.lock:
                    runner.estop = bool(body.get("on", True))
                return self._send(200, {"ok": True, "estop": runner.estop})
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
    ap.add_argument("--policy", default="baseline")
    ap.add_argument("--rover", default="upstream_default")
    ap.add_argument("--prior", default="quail_ridge_v0")
    a = ap.parse_args(argv)
    srv, runner = serve(a.port, a.host, policy=a.policy, rover=a.rover,
                        prior=None if a.prior == "none" else a.prior)
    print(f"[embr-api] http://{a.host}:{a.port}  (GET /state /scene /terrain; POST /reset /mode /command /estop)")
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
