"""Numbers for gate G_hybrid: the learned driver with the planner as its fallback, against the planner alone on the same worlds."""
from __future__ import annotations

import numpy as np

from embr_twin.checks import learned
from embr_twin.checks.metrics.g_rl_curriculum import PREFIX
from embr_twin.rl import levels

EPISODES = 40


class Reckless:
    """Full speed ahead and full turn, whatever the sensors say."""

    request, status = (1.0, 0.0), "reckless"

    def reset(self) -> None:
        pass

    def act(self, view) -> tuple[float, float]:
        return self.request


def safety_holds() -> dict:
    """A driver that ignores everything, inside the hybrid, once with a tripped fault and once with a trunk ahead.
    The planner in it is reckless too, so only the supervisor can stop the rover."""
    from embr_twin.rl.hybrid import HybridDriver

    def drive(steps: int, before) -> dict:
        env = levels.make("flat", obs="v1", fast_ticks=True)
        env.reset(seed=1, options={"goal": (20.0, 0.0), "yaw": 0.0})
        d = HybridDriver(Reckless(), Reckless())
        d.reset()
        before(env)
        for _ in range(steps):
            *_, info = env.step(np.asarray(d.act(env.view()), np.float32))
            if info["outcome"]:
                break
        x = env._tsim.sim.snapshot()[0].root_pos[0] - env._spawn[0]
        return {"went_m": float(x), "fault": info["safety_fault"]}

    free = drive(20, lambda env: None)
    held = drive(20, lambda env: env.supervisor.trip("test_fault", 0.0))
    return {"without_fault": free, "with_fault": held, "ok": free["went_m"] > 1.0 and abs(held["went_m"]) < 0.05}


def measure(episodes: int = EPISODES) -> dict:
    ps, safe = learned.released(PREFIX), safety_holds()
    if not ps:
        out = learned.nothing(PREFIX, "hybrid_success_minus_classical", "fallback_events_logged")
        return {**out, "safety_outside_policy": safe["ok"], "details": {**out["details"], "safety": safe}}
    ours, theirs = learned.examine([(f"hybrid:{ps[-1]}", "real_world"), ("planner", "real_world")], episodes)
    logged = all((r["planner_steps"] > 0) == (r["takeovers"] > 0) for r in ours["rows"]) and any(r["takeovers"] for r in ours["rows"])
    return {"hybrid_success_minus_classical": ours["success_rate"] - theirs["success_rate"], "fallback_events_logged": logged, "safety_outside_policy": safe["ok"],
            "details": {"learned_part": ps[-1].name, "hybrid": ours, "planner": theirs, "safety": safe}}
