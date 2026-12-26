"""One simulation session: the existing SimRunner (one command authority, one safety path), ticked at
the control rate, recorded, and described with provenance.

Autonomy is still asked every 0.2 s, exactly as in training and evaluation, and its request is held in
between. Splitting the 0.2 s action period into 0.02 s ticks changes no pose (tests/test_api_app.py), but a
manual command, a mode change or an e-stop takes effect at the next tick instead of the next period.
"""
from __future__ import annotations

import collections
import math
import threading
import time

import mujoco
import numpy as np

from embr_twin.api import gates, recording
from embr_twin.api.envelope import env, unknown
from embr_twin.api.models import SCHEMA_VERSION, Scenario
from embr_twin.api.scenarios import World
from embr_twin.api.server import SimRunner, clean
from embr_twin.control.authority import CommandRefused

TICK_S = 0.02
AUTO_EVERY = 10  # ticks between two autonomy decisions: 0.2 s
STREAM_HZ = 30.0
JUDGE_AFTER_S = 1.0
MODE_OF = {"hold": "hold", "manual": "manual"}  # every other controller name runs in authority mode "auto"


class Session(SimRunner):
    def __init__(self, scenario: Scenario, seed: int, controller: str = "hold", speed: float = 1.0, live: bool = True,
                 sid: str = "headless", commit: str | None = None) -> None:
        from embr_twin.rl.env import QuailRidgeNavEnv

        self.id, self.scenario, self.seed, self.live, self.commit = sid, scenario, int(seed), live, commit
        self.world = World.of(scenario)
        why = gates.refusal(controller, scenario.task)
        if why:
            raise CommandRefused(why)
        self.controller = controller if controller not in MODE_OF else "classical"
        self.policies: dict[str, object] = {}
        self.events: list[dict] = []
        self.paused, self._steps, self.last_teleop_seq = False, 0, None
        self._teleop_owner, self._teleop_until = None, 0.0
        self.message: str | None = None  # latest serialisable state, replaced as a whole
        self.message_seq = 0
        self._last_build, self._rate = 0.0, collections.deque(maxlen=60)
        e = QuailRidgeNavEnv(self.world.config(TICK_S))
        super().__init__(policy=self._policy(self.controller), rover=scenario.rover, speed=speed, mode="hold", env=e)
        self.policy_name = self.controller
        if controller != "hold":
            self.choose(controller)

    def _policy(self, name: str):
        if name not in self.policies:
            order = None
            if self.scenario.task == "search":
                from embr_twin.mission.executive import MissionOrder

                order = MissionOrder(mission_id=f"{self.scenario.id}-{self.seed}", area=tuple(self.scenario.search_area),
                                     time_budget_s=self.scenario.time_budget_s)
            self.policies[name] = gates.load(name, self.scenario.task, order)
        return self.policies[name]

    # ---- episode -----------------------------------------------------------------------------
    def reset(self, seed: int = 0, centre=None, goal=None, mode: str = "hold") -> dict:
        """Start (again) from the scenario and the session's own seed."""
        from embr_twin.autonomy.view import start_episode

        with self.lock:
            self.obs, self.reset_info = self.env.reset(seed=self.seed, options=self.world.reset_options(self.env.dem, self.seed))
            self.last_info, self.last_decision, self.assisted = {}, None, False
            for p in self.policies.values():
                start_episode(p)
            self.rec, self.judged, self.replay_id, self._judge_at = recording.Recording(), None, None, None
            self._held, self._held_left, self._held_gen = (0.0, 0.0), 0, -1
            self.t0 = self.sim_time()
            self.world_sha = recording.world_sha(self.env)
            self._free = self._free_rocks()
            self._seen = {"mode": ("hold", None), "fault": None, "log": 0, "reason": None, "reason_t": -1e9, "probe": "STOWED",
                          "tracks": set(), "estop": self.control.estop}
            self.control.new_episode("hold")
            self.event("episode", f"World {self.world_sha[:8]} built from seed {self.seed}; rover {self.env.start.status}")
            self._publish(force=True)
            return {"ok": True, **self.control.snapshot()}

    def event(self, kind: str, text: str) -> None:
        self.events.append({"seq": len(self.events), "t": round(self.sim_time(), 2), "kind": kind, "text": text})

    @property
    def mission(self):
        p = self.policies.get("classical")
        return p if self.scenario.task == "search" else None

    def _auto(self):
        """The autonomy's request, asked every AUTO_EVERY ticks and held in between."""
        from embr_twin.autonomy.view import choose_action

        if self._held_left <= 0 or self._held_gen != self.control.generation:
            m = self.mission
            if m is None:
                self._held = tuple(float(v) for v in choose_action(self.policy, self.env, self.obs))
            else:
                self._held = tuple(float(v) for v in m.act(self.env.view()))
                if m.probe_command:
                    self.env.request_probe(m.probe_command)
                    self.rec.probe.append((len(self.rec.rows), m.probe_command))
            self._held_left, self._held_gen = AUTO_EVERY, self.control.generation
        self._held_left -= 1
        return self._held

    def tick(self) -> None:
        with self.lock:
            d = self.control.decide(self.sim_time(), self._auto)
            while d.generation != self.control.generation:  # e-stop or mode change while autonomy was thinking
                d = self.control.decide(self.sim_time(), self._auto)
            self.last_decision = d
            parked = d.source == "hold" and self.env.supervisor.fault is not None
            if d.source in ("terminal", "estop") or self.env.over or parked:
                # A latched fault parks the rover without running the episode clock, so that the
                # operator can look, re-arm and continue.
                k = recording.COAST_STOP if d.source == "estop" else recording.COAST_HOLD
                self.obs = self.env.coast()
            else:
                k = {"auto": recording.STEP_AUTO, "manual": recording.STEP_MANUAL}.get(d.source, recording.STEP_HOLD)
                self.assisted |= d.source == "manual"
                self.obs, _, term, trunc, self.last_info = self.env.step((d.vx, d.wz), source=d.source)
                m = self.mission
                if term or trunc:
                    self._finish(self.last_info["outcome"])
                elif m is not None and m.done:
                    self._finish(m.state)
                elif self.env.supervisor.fault and self.control.mode != "hold":
                    self.control.set_mode("hold")
            if self.judged is None:
                self.rec.add(k, d.vx, d.wz, self.env)
                if self._judge_at is not None and self.sim_time() >= self._judge_at - 1e-9:
                    self._judge()
            self._rate.append((time.monotonic(), self.sim_time()))
            self._watch()
            self._publish()

    def _finish(self, outcome: str) -> None:
        self.last_info = {**self.last_info, "outcome": outcome, "episode_over": True}
        self.control.end_episode(outcome)
        self._judge_at = self.sim_time() + JUDGE_AFTER_S

    def _judge(self) -> None:
        """Compare the finished episode with the truth. Only after the end; autonomy never sees this."""
        e, out, src = self.env, self.last_info.get("outcome"), "judged on simulator truth after the episode"
        c = lambda v, u: env(v, u, "COMPUTED", src, self.sim_time())  # noqa: E731
        info = {"outcome": out, "assisted": self.assisted,
                "metrics": {"time": c(e.t, "s"), "path_length": c(e._path_len, "m"), "max_tilt": c(math.degrees(e._max_tilt), "deg"),
                            "safety_interventions": c(e.supervisor.interventions, "ticks"),
                            "obstacle_contact_time": c(e._contact_steps * TICK_S, "s"),
                            "longest_contact": c(e._contact_longest * TICK_S, "s"),
                            "position_estimate_error": c(e._odom_error(e._tsim.sim.snapshot()[0]), "m")}}
        if self.mission is None:
            info["success"] = out == "success"
            info["metrics"]["distance_to_goal"] = c(self.last_info.get("distance"), "m")
        else:
            from embr_twin.eval.mission import adjudicate

            rep = self.mission.report()
            if not self.mission.done:
                rep["state"], rep["reason"] = "ABORTED", out
            g = e._tsim.sim.snapshot()[0]
            hs = [{"x": h.x, "y": h.y, "peak_c": h.peak_c, "sigma": h.sigma, "buried": h.buried} for h in e.scene.hotspots]
            r = adjudicate(hs, rep, {"x": g.root_pos[0], "y": g.root_pos[1], "speed": g.actual_vx_body, "home_x": e._spawn[0], "home_y": e._spawn[1]},
                           e._contact_steps, min(len(hs), 3), longest_contact_s=e._contact_longest * TICK_S)
            info["success"], info["leaned"] = r["success"], r["leaned"]
            info["metrics"].update(
                hotspots_found=c(r["unique_hotspots"], "count"), hotspots_present=c(r["hotspots"], "count"),
                false_registrations=c(r["false_registrations"], "count"), double_registrations=c(r["double_registrations"], "count"),
                repeats_rejected=c(r["genuine_repeat_rejections"], "count"), home_error=c(r["home_error_m"], "m"),
                area_seen=env(100 * r["coverage"], "%", "COMPUTED", "mission coverage map", self.sim_time()))
            info["reason"] = rep["reason"]
        self.judged = info
        self.event("episode", f"Episode over: {str(out).replace('_', ' ').lower()}" + (", all goals met" if info["success"] else
                                                                                               ", but it pressed against an obstacle for too long" if info.get("leaned") else ""))
        if self.live:
            threading.Thread(target=self.save_replay, daemon=True).start()

    def save_replay(self) -> str:
        with self.lock:
            if self.replay_id:
                return self.replay_id
            rec = recording.Recording()
            rec.rows, rec.probe, rec.rearm = list(self.rec.rows), list(self.rec.probe), list(self.rec.rearm)
            if not rec.rows:
                raise CommandRefused("nothing has happened yet")
            meta = {"scenario": self.scenario.id, "scenario_version": self.scenario.version, "title": self.scenario.title,
                    "task": self.scenario.task, "rover": self.scenario.rover, "seed": self.seed, "controller": self.controller,
                    "tick_s": TICK_S, "scenario_record": self.scenario.model_dump(), "prior": self.world.prior_name,
                    "prior_sha256": self.world.prior_sha256, "world_sha256": self.world_sha, "commit": self.commit,
                    "duration": env(len(rec.rows) * TICK_S, "s", "SIM_STATE", "simulation clock"),
                    "result": self.judged, "events": [dict(e) for e in self.events], "live": self.live}
            heights, world, done = self.heights(), self.world_view(), self.judged is not None
        rid = recording.save(rec, clean(meta), heights, clean(world))
        with self.lock:
            if done:
                self.replay_id = rid
                self.event("session", f"Recorded as {rid}")
        return rid

    # ---- operator ---------------------------------------------------------------------------
    def choose(self, name: str) -> int:
        """Give the authority to a controller by name, or hold."""
        why = gates.refusal(name, self.scenario.task)
        if why:
            raise CommandRefused(why)
        with self.lock:
            if name not in MODE_OF:
                p = self._policy(name)
                g = self.set_mode("auto")
                self.policy, self.controller, self.policy_name = p, name, name
            else:
                g = self.set_mode(MODE_OF[name])
            if name == "manual":
                self.speed = 1.0  # a person drives in real time
                self.last_teleop_seq = None
            self._watch()
            self._publish(force=True)
            return g

    def set_speed(self, speed: float) -> None:
        with self.lock:
            if speed != 1.0 and self.control.mode == "manual":
                raise CommandRefused("manual driving runs in real time")
            self.speed = float(speed)

    def teleop(self, client: str, left: float, right: float, seq: int, generation: int | None) -> None:
        """Left and right side sticks. Old or repeated numbers and a second driver are refused."""
        now = time.monotonic()
        with self.lock:
            if self._teleop_owner not in (None, client) and now < self._teleop_until:
                raise CommandRefused("another client is driving")
            if self._teleop_owner == client and self.last_teleop_seq is not None and seq <= self.last_teleop_seq:
                raise CommandRefused(f"stale sequence number {seq}, last was {self.last_teleop_seq}")
            self.command(0.5 * (left + right), 0.5 * (right - left), generation)
            self._teleop_owner, self._teleop_until, self.last_teleop_seq = client, now + self.control.ttl, seq

    def client_gone(self, client: str) -> None:
        """A closed connection stops driving at once; it does not wait for the deadman."""
        with self.lock:
            if self._teleop_owner == client:
                self._teleop_owner = None
                if self.control.mode == "manual":
                    self.control.set_mode("manual")  # new generation, no stored command

    def set_estop(self, on: bool) -> None:
        super().set_estop(on)
        with self.lock:
            self._watch()
            self._publish(force=True)

    def rearm(self) -> bool:
        with self.lock:
            fault = self.env.supervisor.fault
            if fault is None:
                return True
            if self.judged is None:
                self.rec.rearm.append(len(self.rec.rows))
            ok = super().rearm()
            self.event("rearm", f"Re-armed after {fault}" if ok else f"Re-arm refused: {self.env.supervisor.fault} persists")
            self._publish(force=True)
            return ok

    def pause(self, on: bool) -> None:
        with self.lock:
            if on != self.paused:
                self.paused = on
                self.event("session", "Paused" if on else "Resumed")
            self._publish(force=True)

    def step_once(self) -> None:
        with self.lock:
            if not self.paused:
                raise CommandRefused("pause first; a single step only makes sense while paused")
            self._steps = AUTO_EVERY

    # ---- loop -------------------------------------------------------------------------------
    def _loop(self) -> None:
        due = time.monotonic()
        while not self._stop.is_set():
            if self.paused and self._steps <= 0:
                with self.lock:
                    self._publish(every=0.1)
                self._stop.wait(0.03)
                due = time.monotonic()
                continue
            self._steps = max(0, self._steps - 1)
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 - a dead loop must be visible, not silent
                self.error = f"{type(e).__name__}: {e}"
                self.control.set_estop(True)
                self.event("fault", f"Simulation stopped: {self.error}")
                self._publish(force=True)
                raise
            due += TICK_S / self.speed
            now = time.monotonic()
            if now - due > 0.25:
                due = now  # cannot keep up: run slower and say so, never skip physics
            self._stop.wait(max(0.0005, due - now))

    # ---- what happened ------------------------------------------------------------------------
    def _watch(self) -> None:
        s, c, sup = self._seen, self.control, self.env.supervisor
        now = self.sim_time()
        if c.estop != s["estop"]:
            s["estop"] = c.estop
            self.event("estop", "Emergency stop latched" if c.estop else "Emergency stop reset; rover holds")
        mode = (c.mode, self.controller if c.mode == "auto" else None)
        if mode != s["mode"]:
            if not c.estop and not c.terminal:
                self.event("mode", {"hold": "Holding", "manual": "Manual control"}.get(c.mode, f"{gates.LABELS[self.controller]} control"))
            s["mode"] = mode
        if sup.fault != s["fault"]:
            if sup.fault:
                self.event("fault", f"Safety fault latched: {sup.fault.replace('_', ' ')}")
            s["fault"] = sup.fault
        if sup.reason and not sup.fault and (sup.reason != s["reason"] or now - s["reason_t"] > 5.0):
            self.event("intervention", f"Safety limited the request: {sup.reason.replace('_', ' ')}")
        if sup.reason:
            s["reason"], s["reason_t"] = sup.reason, now
        probe = self.env._sens.probe_state
        if probe != s["probe"]:
            if probe in ("DEPLOYING", "SAMPLING", "STOWED", "FAULT"):
                self.event("probe", f"Probe {probe.lower()}")
            s["probe"] = probe
        m = self.mission
        if m is not None:
            for k in m.cands:
                if k.track not in s["tracks"]:
                    s["tracks"].add(k.track)
                    self.event("detection", f"Heat seen, track {k.track}")
            for e in m.log[s["log"]:]:
                self.event("mission", f"{e['from'].replace('_', ' ').capitalize()} to {e['to'].replace('_', ' ').lower()}: {e['reason']}")
            s["log"] = len(m.log)

    def rate(self) -> float | None:
        """Simulated seconds per wall second over the last ticks."""
        if self.paused or len(self._rate) < 10:
            return None
        (w0, s0), (w1, s1) = self._rate[0], self._rate[-1]
        return (s1 - s0) / (w1 - w0) if w1 > w0 else None

    def _publish(self, force: bool = False, every: float = 1.0 / STREAM_HZ) -> None:
        now = time.monotonic()
        if not self.live or not (force or now - self._last_build >= every - TICK_S / 4) or not hasattr(self, "last_info"):
            return
        self._last_build = now
        self.message_seq += 1
        self.message = self.state_message()

    # ---- views --------------------------------------------------------------------------------
    def state_message(self) -> dict:
        with self.lock:
            e, c, sup = self.env, self.control, self.env.supervisor
            gt, sens = e._tsim.sim.snapshot()
            t, est, d = float(gt.sim_time), e.estimator, self.last_decision
            fault = e.lidar_fault()
            S = lambda v, u, s: env(v, u, "SENSOR", s, t)  # noqa: E731
            C = lambda v, u, s: env(v, u, "COMPUTED", s, t)  # noqa: E731
            X = lambda v, u, s: env(v, u, "SIM_STATE", s, t)  # noqa: E731
            view = e.view()
            therm = [float(v) for v in sens.thermal_c]
            values = {
                "sim_time": X(t - self.t0, "s", "simulation clock since the episode started"),
                "real_time_factor": C(self.rate(), "x", "simulated seconds per wall second"),
                "speed": S(est.v, "m/s", "wheel encoders"),
                "speed_true": X(gt.actual_vx_body, "m/s", "sim.robot.vel_body.x"),
                "speed_limit": env(e._tsim.request_max_vx, "m/s", "SOURCE", f"rover preset {self.scenario.rover}"),
                "roll": S(math.degrees(view.roll), "deg", "imu"),
                "pitch": S(-math.degrees(view.pitch), "deg", "imu, nose up positive"),
                "yaw_rate": S(math.degrees(view.yaw_rate), "deg/s", "imu gyro"),
                "heading": C((90.0 - math.degrees(est.yaw)) % 360.0, "deg", "estimator, grid bearing"),
                "position_sigma": C(est.sigma_m, "m", "estimator (wheels, gyro, GNSS)"),
                "distance_driven": S(e._odom_total, "m", "wheel encoders"),
                "battery": unknown("%", "no battery model or measurement exists (registry: battery.capacity)"),
                "motor_current": unknown("A", "no drive current model or measurement exists"),
                "camera": env(None, "1", "UNAVAILABLE", "the simulated rover has no camera"),
                "tilt_slow_limit": env(math.degrees(sup.slow_tilt_rad), "deg", "SOURCE", "safety supervisor: speed is cut above this tilt"),
                "tilt_stop_limit": env(math.degrees(sup.stop_tilt_rad), "deg", "SOURCE", "safety supervisor: motion stops above this tilt"),
                "obstacle_stop_range": env(sup.stop_range_m, "m", "SOURCE", "safety supervisor: forward drive is blocked inside this range"),
                "lidar_min": S(min(sens.lidar_ranges) if fault is None and sens.lidar_ranges else None, "m", "lidar"),
                "thermal_max": S(max(therm) if therm else None, "degC", "thermal"),
                "ambient": S(sens.ambient_c, "degC", "thermal"),
                "probe_temp": S(sens.probe_c if sens.probe_valid else None, "degC", "probe tip"),
                "time_budget": env(self.scenario.time_budget_s, "s", "SOURCE", f"scenario {self.scenario.id} v{self.scenario.version}"),
            }
            for name in sens.encoder_vel:
                k = name.replace("_maxon", "")
                values[f"wheel_speed.{k}"] = S(sens.encoder_vel[name], "rad/s", f"encoder {k}")
                values[f"wheel_torque.{k}"] = X(gt.applied_torque.get(name), "N m", f"sim.actuator.{k}")
            values["wheel_torque_limit"] = env(e._tsim.params.max_wheel_torque, "N m", "SOURCE", f"rover preset {self.scenario.rover}")
            m = self.mission
            if m is None:
                g = e.goal
                values["distance_to_goal"] = C(math.hypot(g[0] - est.x, g[1] - est.y), "m", "goal and position estimate")
                p, goal, gk = self.policy, (float(g[0]), float(g[1])), "goal"
            else:
                p = m.planner
                values["hotspots_registered"] = C(len(m.registry.records), "count", "mission registry")
                values["repeats_rejected"] = C(len(m.rejected), "count", "mission registry")
                values["area_seen"] = C(100 * m.coverage.fraction, "%", "mission coverage map")
                if m.home is not None:
                    values["distance_home"] = C(math.hypot(m.home[0] - est.x, m.home[1] - est.y), "m", "home and position estimate")
                goal, gk = ((m.active.map_xy, "hot spot") if m.active else (m.home, "home") if m.state in ("RETURN", "HOME_CHECK")
                            else (m.viewpoint, "viewpoint") if m.viewpoint else (None, None))
            running = c.mode == "auto"
            path = [(float(a), float(b)) for a, b in getattr(p, "path", [])] if running else []
            out = {
                "type": "state", "schema_version": SCHEMA_VERSION, "session_id": self.id, "seq": self.message_seq,
                "tick": len(self.rec.rows), "t": t,
                "robot": {"provenance": "SIM_STATE", "source": "mujoco free body `root`", "t": t, "pos_enu": gt.root_pos,
                          "quat_wxyz": gt.root_quat_wxyz, "vel_body": self._vel_body(gt),
                          "wheel_angle_rad": {k.replace("_maxon", ""): v for k, v in gt.joint_pos.items()},
                          "moved_rocks": self._moved()},
                "estimate": {"provenance": "COMPUTED", "source": "estimator (wheels, gyro, GNSS)", "t": t, "x": est.x, "y": est.y,
                             "yaw": est.yaw, "sigma_m": est.sigma_m},
                "control": {"mode": c.mode, "controller": self.controller, "source": d.source if d else None,
                            "reason": d.reason if d else None, "generation": c.generation, "paused": self.paused,
                            "last_teleop_seq": self.last_teleop_seq},
                "supervisor": {"estop": c.estop, "fault": sup.fault, "reason": sup.reason, "terminal": c.terminal,
                               "interventions": C(sup.interventions, "ticks", "safety supervisor: ticks with a changed request")},
                "sensors": {
                    "lidar": {"provenance": "SENSOR", "source": "lidar (2D fan)", "t": sens.lidar_stamp_sim, "valid": fault is None,
                              "fault": fault, "ranges_m": list(sens.lidar_ranges) if fault is None else [],
                              "angles_rad": list(sens.lidar_angles) if fault is None else [], "max_range_m": sens.lidar_max_range},
                    "thermal": {"provenance": "SENSOR", "source": "thermal bins", "t": t, "temps_c": therm,
                                "angles_rad": list(sens.thermal_angles), "ranges_m": [float(v) for v in view.thermal_range_m]},
                    "probe_state": sens.probe_state},
                "tracks": self._tracks(t), "mission": None,
                "route": {"provenance": "COMPUTED", "source": f"{self.controller} planner", "t": t,
                          "status": getattr(p, "status", None) if running else None,
                          "goal": goal, "goal_kind": gk, "path": path},
                "values": values}
            if m is not None:
                out["mission"] = {"state": m.state, "reason": m.reason, "done": m.done, "area": list(self.scenario.search_area),
                                  "provenance": "COMPUTED", "source": "mission executive"}
            return clean(out)

    @staticmethod
    def _vel_body(gt) -> tuple[float, float, float]:
        q, out = np.array(gt.root_quat_wxyz), np.zeros(3)
        mujoco.mju_negQuat(q, q)
        mujoco.mju_rotVecQuat(out, np.array(gt.root_linvel_world), q)
        return tuple(float(v) for v in out)

    def _free_rocks(self) -> dict[int, tuple[int, np.ndarray]]:
        md, d, out = self.env._tsim.sim.model, self.env._tsim.sim.data, {}
        for i in range(len(self.env.scene.rocks) if self.env.scene else 0):
            b = mujoco.mj_name2id(md, mujoco.mjtObj.mjOBJ_BODY, f"obs_rock{i}")
            if b >= 0:
                out[i] = (b, d.xpos[b].copy())
        return out

    def _moved(self) -> list[dict]:
        d = self.env._tsim.sim.data
        return [{"index": i, "pos_enu": tuple(d.xpos[b]), "quat_wxyz": tuple(d.xquat[b])} for i, (b, p0) in self._free.items()
                if np.abs(d.xpos[b] - p0).max() > 0.005]

    def _tracks(self, t: float) -> dict:
        out = {"provenance": "COMPUTED", "source": "mission target registry (thermal, probe, estimator)", "t": t,
               "candidates": [], "registered": [], "unconfirmed": [], "repeats": []}
        m = self.mission
        if m is not None:
            amb = self.env._sens.ambient_c
            mk = lambda k, x, y, s, c, **kw: {"key": str(k), "x": float(x), "y": float(y), "sigma_m": s, "temp_c": c, **kw}  # noqa: E731
            out["candidates"] = [mk(k.track, *k.map_xy, None, k.max_c + amb, active=k is m.active) for k in m.cands if k.samples]
            out["registered"] = [mk(r.key.rsplit(":", 1)[-1], r.x, r.y, r.sigma_m, r.probe_c, sightings=r.sightings)
                                 for r in m.registry.records.values()]
            out["unconfirmed"] = [mk(u["track"], u["x"], u["y"], None, u["peak_c"]) for u in m.unconfirmed]
            out["repeats"] = [mk(r["track"], r["x"], r["y"], None, r["peak_c"]) for r in m.rejected]
        return out

    def coverage_message(self) -> dict | None:
        m = self.mission
        if m is None:
            return None
        from embr_twin.mission.coverage import CELL

        seen = m.coverage.seen
        return {"type": "coverage", "schema_version": SCHEMA_VERSION, "provenance": "COMPUTED", "source": "mission coverage map",
                "t": self.sim_time(), "area": list(m.coverage.box), "cell_m": CELL, "nx": seen.shape[1], "ny": seen.shape[0],
                "seen": "".join("1" if v else "0" for v in seen.ravel())}

    def truth_message(self) -> dict:
        with self.lock:
            e, t = self.env, self.sim_time()
            hs = e.scene.hotspots if e.scene else []
            return clean({"type": "debug_truth", "schema_version": SCHEMA_VERSION, "label": "GROUND TRUTH (debug)", "provenance": "SIM_STATE",
                          "source": "hidden simulator state; never given to autonomy", "t": t,
                          "hotspots": [{"x": h.x, "y": h.y, "z": h.z, "peak_c": h.peak_c, "sigma_m": h.sigma, "buried": h.buried} for h in hs],
                          "estimate_error_m": e._odom_error(e._tsim.sim.snapshot()[0]),
                          "ground_friction": e.scene.ground_friction if e.scene else None, "touching": e._tsim.obstacle_contacts()})

    def world_view(self) -> dict:
        """What stands on the ground in this world. Drawn for the operator; autonomy has to sense it."""
        sc, e = self.env.scene, self.env
        return {"provenance": "SIM_STATE", "source": f"sampled from {self.world.prior_name}, seed {self.seed}", "world_sha256": self.world_sha,
                "patch": {"west_E": e.belief.centre_E - e.belief.half_size, "north_N": e.belief.centre_N + e.belief.half_size, "H0": e.belief.H0,
                          "spacing": e.belief.spacing, "half_size": e.belief.half_size},
                "goal": e.goal.tolist() if self.scenario.task == "drive" else None,
                "search_area": list(self.scenario.search_area) if self.scenario.search_area else None,
                "trees": [{"x": q.x, "y": q.y, "z": q.z, "dbh": q.dbh, "height": q.height} for q in sc.trees],
                "rocks": [{"index": i, "x": r.x, "y": r.y, "z": float(self._free[i][1][2]) if i in self._free else r.z, "rx": r.rx,
                           "ry": r.ry, "rz": r.rz, "yaw": r.yaw, "free": i in self._free} for i, r in enumerate(sc.rocks)],
                "logs": [{"x": q.x, "y": q.y, "z0": q.z if q.z0 is None else q.z0, "z1": q.z if q.z1 is None else q.z1,
                          "length": q.length, "radius": q.radius, "yaw": q.yaw} for q in sc.logs]}

    def heights(self) -> np.ndarray:
        """The heightfield physics collides with, read back from the compiled model: float32, row 0 north."""
        from embr_twin.sim.upstream_adapter import ELEVATION_RANGE_M

        ts = self.env._tsim
        adr, n = int(ts.sim.model.hfield_adr[ts.hfield_id]), ts.n
        raw = ts.sim.model.hfield_data[adr: adr + n * n].reshape(n, n).astype(np.float64)
        return np.flipud(raw * ELEVATION_RANGE_M - ELEVATION_RANGE_M / 2).astype(np.float32)

    def info(self) -> dict:
        c = self.control
        return {"session_id": self.id, "scenario": self.scenario.id, "scenario_version": self.scenario.version, "title": self.scenario.title,
                "task": self.scenario.task, "seed": self.seed, "controller": self.controller, "rover": self.scenario.rover,
                "state": "error" if self.error else c.terminal or ("estop" if c.estop else "paused" if self.paused else c.mode),
                "speed": env(self.speed, "x", "COMPUTED", "requested simulation speed"), "terrain_id": f"session-{self.id}",
                "ws": f"/ws/sessions/{self.id}", "events": list(self.events)}


def run_headless(scenario: Scenario, seed: int, controller: str, should_stop=None, on_progress=None, commit=None) -> Session | None:
    """One episode as fast as the machine allows, with the same code a live session uses. None if stopped."""
    s = Session(scenario, seed, controller, live=False, commit=commit)
    limit, n = s.env.cfg.max_episode_s, 0
    while s.judged is None:
        s.tick()
        n += 1
        if n % 100 == 0:
            if should_stop and should_stop():
                s.env.close()
                return None
            if on_progress:
                on_progress(s.env.t, limit)
            if s.control.terminal is None and s.control.mode != "auto":
                # a latched safety fault with no operator to re-arm it ends the episode
                s._finish("fault_stop")
    return s


class SessionManager:
    MAX = 2  # live sessions; each one steps physics in real time

    def __init__(self, commit: str | None = None) -> None:
        self.sessions: dict[str, Session] = {}
        self.lock, self.commit, self._n = threading.Lock(), commit, 0

    def create(self, scenario: Scenario, seed: int, controller: str, speed: float) -> Session:
        import secrets

        why = gates.refusal(controller, scenario.task)
        if why:
            raise CommandRefused(why)
        with self.lock:
            if len(self.sessions) >= self.MAX:
                raise CommandRefused(f"{self.MAX} sessions are already running; close one first", 429)
            s = Session(scenario, seed, controller, speed, sid=secrets.token_hex(4), commit=self.commit)
            self.sessions[s.id] = s
            s.start()
            return s

    def get(self, sid: str) -> Session:
        if sid not in self.sessions:
            raise KeyError(f"no session {sid!r}")
        return self.sessions[sid]

    def close(self, sid: str) -> None:
        with self.lock:
            s = self.get(sid)
            del self.sessions[sid]
        s.stop()
        s.env.close()

    def close_all(self) -> None:
        for sid in list(self.sessions):
            self.close(sid)
