"""Numbers for gate G_safety, measured on the driving rover. Stop times are until the rover stands still, not until the command is zero."""
from __future__ import annotations

import math

import numpy as np

from embr_twin.api.server import SimRunner
from embr_twin.checks import fixtures
from embr_twin.control.authority import CommandAuthority, CommandRefused
from embr_twin.eval.mission import STILL_M_S
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
from embr_twin.rl.safety import SafetySupervisor

TICK_S = 0.02


class CountingSupervisor(SafetySupervisor):
    """The real supervisor, which also notes who asked, what was asked and what it allowed."""

    def filter(self, vx, wz, s, manual=False):
        out = super().filter(vx, wz, s, manual)
        self.__dict__.setdefault("seen", []).append((s.t, manual, (vx, wz), out))
        return out


class Straight:
    """Autonomy that only wants to go ahead."""

    def reset(self):
        pass

    def act(self, view):
        return 1.0, 0.0


def runner(height=lambda x, y: 0.0 * x, **env) -> SimRunner:
    """The program that every interface drives through, on an analytic ground, ticked by hand every 20 ms."""
    e = QuailRidgeNavEnv(EnvConfig(scene_prior=None, action_period_s=TICK_S, **env), dem=fixtures.dem_of(height))
    e.supervisor = CountingSupervisor()
    r = SimRunner(policy=Straight(), mode="hold", env=e)
    r.reset(seed=0, centre=(0.0, 0.0), goal=(35.0, 0.0))
    now = {"t": 0.0}
    r.control = CommandAuthority(clock=lambda: now["t"])
    r.wall = now
    return r


def tick(r: SimRunner, manual: tuple[float, float] | None = None) -> float:
    """One tick, with a person's command first if there is one. Returns the true speed."""
    r.wall["t"] += TICK_S
    if manual and r.control.mode == "manual":
        r.control.submit(*manual, r.sim_time())
    r.tick()
    return abs(r.env._tsim.sim.snapshot()[0].actual_vx_body)


def up_to_speed(r: SimRunner, source: str, seconds: float = 3.0) -> float:
    r.control.set_mode(source)
    for _ in range(int(seconds / TICK_S)):
        v = tick(r, (1.0, 0.0) if source == "manual" else None)
    return v


def time_to_stop(r: SimRunner, manual=None, limit_s: float = 5.0) -> float:
    """Seconds until the rover stands still and stays so for half a second."""
    speeds = [tick(r, manual) for _ in range(int(limit_s / TICK_S))]
    moving = np.flatnonzero(np.array(speeds) > STILL_M_S)
    return float((moving[-1] + 1 if len(moving) else 0) * TICK_S) if len(moving) < len(speeds) - 25 else math.inf


def stale_sensor(source: str, how: str) -> dict:
    """The scan stops arriving while driving: flagged by the driver ("dropout"), or silently repeated ("frozen")."""
    r = runner()
    v = up_to_speed(r, source)
    sim = r.env._tsim.sim
    if how == "dropout":
        sim.sensors.lidar_dropout = True
    else:
        old = sim.sensors.lidar.scan(sim.model, sim.data)
        sim.sensors.lidar.scan = lambda m, d: {k: list(q) if isinstance(q, list) else q for k, q in old.items()}
    stop = time_to_stop(r, (1.0, 0.0) if source == "manual" else None)  # the person keeps pushing
    return {"source": source, "how": how, "speed_before": v, "stop_s": stop, "fault": r.env.supervisor.fault}


def dome(x, y, radius: float = 8.0, steepest: float = 1.2):
    """A hill that gets steeper all the way out, gently enough for a belly 5 cm above the ground. 45 degrees after 8 m."""
    d, end = np.hypot(x, y), radius * steepest
    return np.where(d < end, -d * d / (2 * radius), -end * steepest / 2 - steepest * (np.minimum(d, 25.0) - end))


def tilt() -> dict:
    """Down a hill that gets too steep: the supervisor must trip in the tick the limit is passed, and stay tripped."""
    r = runner(dome, tip_limit_rad=1.5)
    r.control.set_mode("auto")
    tripped_at = passed_at = None
    allowed = []
    for _ in range(int(60 / TICK_S)):
        g = r.env._tsim.sim.snapshot()[0]
        over = max(abs(g.roll), abs(g.pitch)) > r.env.supervisor.stop_tilt_rad
        tick(r)
        if over and passed_at is None:
            passed_at = r.sim_time()
        if r.env.supervisor.fault and tripped_at is None:
            tripped_at = r.sim_time()
        if tripped_at is not None:
            allowed.append(r.env.supervisor.seen[-1][3])
            if len(allowed) > 50:
                break
    refused = not r.rearm()  # still on the bank
    return {"fault": r.env.supervisor.fault, "late_s": None if None in (tripped_at, passed_at) else tripped_at - passed_at,
            "nothing_allowed_after": bool(allowed) and all(a == (0.0, 0.0) for a in allowed), "rearm_refused_on_the_bank": refused}


def estop() -> dict:
    """Pressed while driving: stands still, stays latched through mode changes, commands and a new episode, and never restarts by itself."""
    r = runner()
    v = up_to_speed(r, "auto")
    r.control.set_estop(True)
    stop, refused = time_to_stop(r), 0
    for ask in (lambda: r.control.set_mode("auto"), lambda: r.control.set_mode("manual"), lambda: r.control.submit(1.0, 0.0, r.sim_time())):
        try:
            ask()
        except CommandRefused:
            refused += 1
    r.control.new_episode("auto")
    still = max(tick(r) for _ in range(50))
    r.control.set_estop(False)
    released = max(tick(r) for _ in range(50))
    return {"speed_before": v, "stop_s": stop, "requests_refused": refused, "speed_while_latched": still, "speed_after_release": released,
            "mode_after_release": r.control.mode}


def uses_supervisor(source: str) -> dict:
    """Every tick with this source goes through the supervisor, what drives the wheels is what it allowed, and it can say no."""
    r = runner()
    sent, real = [], r.env._tsim.drive
    r.env.cfg.drive_loop = False  # so that the wheels get the supervisor's answer itself, not the speed loop's
    r.env._tsim.drive = lambda vx, wz, *a, **k: (sent.append((vx, wz)), real(vx, wz, *a, **k))[1]
    r.env.supervisor.seen = []
    up_to_speed(r, source, 1.0)
    r.env.supervisor.trip("test", r.sim_time())
    n = len(sent)
    for _ in range(10):
        r.env._advance(*[r.env._tsim.request_max_vx, 0.0], source)
    seen = r.env.supervisor.seen
    flags = {m for _, m, _, _ in seen}
    return {"ticks": len(sent), "checked": len(seen), "identical": [a == b[3] for a, b in zip(sent, seen)].count(False) == 0,
            "asked_for_motion": any(q[0] > 0 for *_, q, _ in seen), "moved_after_a_fault": any(a != (0.0, 0.0) for a in sent[n:]),
            "marked_as_manual": flags == {True}}


def deadman() -> dict:
    """The person's link goes quiet at full speed."""
    r = runner()
    v = up_to_speed(r, "manual")
    return {"speed_before": v, "stop_s": time_to_stop(r)}


def covered(u: dict, manual: bool) -> bool:
    return (u["ticks"] == u["checked"] > 0 and u["identical"] and u["asked_for_motion"] and not u["moved_after_a_fault"]
            and u["marked_as_manual"] == manual)


def measure() -> dict:
    stale = [stale_sensor(s, h) for s in ("auto", "manual") for h in ("dropout", "frozen")]
    t, e, d, m, a = tilt(), estop(), deadman(), uses_supervisor("manual"), uses_supervisor("auto")
    return {"stale_sensor_stop_s": max(s["stop_s"] for s in stale),
            "tilt_trip_ok": t["fault"] == "tilt" and t["late_s"] is not None and t["late_s"] <= TICK_S + 1e-9 and t["nothing_allowed_after"] and t["rearm_refused_on_the_bank"],
            "estop_latched": e["requests_refused"] == 3 and e["speed_while_latched"] < STILL_M_S and e["mode_after_release"] == "hold" and e["speed_after_release"] < STILL_M_S,
            "manual_uses_supervisor": covered(m, True), "auto_uses_supervisor": covered(a, False), "deadman_stop_s": d["stop_s"],
            "details": {"stale": stale, "tilt": t, "estop": e, "deadman": d, "manual": m, "auto": a, "standing_still_m_s": STILL_M_S}}
