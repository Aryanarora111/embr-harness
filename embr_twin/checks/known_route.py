"""Could the rover have made this drive at all? A lost exam drive again, with the way drawn by hand.

    python -m embr_twin.checks.known_route --draw 3 --via=-6.6,1.2 --via=-10.8,0.6 --via=-13.4,-0.9
    python -m embr_twin.checks.known_route --draw 3 --planner --limit 600

DIAGNOSIS ONLY: the follower knows the true position, which no controller may. If it arrives, the ground and the motors allow
the drive and the loss belongs to the planner. If it does not, that proves nothing: another way may exist. `--planner`
runs the normal planner instead, with another time limit, to tell "too slow" from "never".
"""
from __future__ import annotations

import argparse
import json
import math
import tempfile

import numpy as np

from embr_twin.forecast.study import Study
from embr_twin.forecast.tasks import _dem, _files


def follow(x: float, y: float, yaw: float, to: tuple[float, float]) -> tuple[float, float]:
    """Turn towards the point, then drive."""
    e = math.remainder(math.atan2(to[1] - y, to[0] - x) - yaw, 2 * math.pi)
    return (1.0 if abs(e) < 0.6 else 0.0, float(np.clip(2 * e, -1, 1)))


def run(study: str, scenario: str, draw: int, via: list[tuple[float, float]] = (), planner: bool = False, limit_s: float = 150.0) -> dict:
    from embr_twin.autonomy.view import choose_action, start_episode
    from embr_twin.forecast.site import LegSampler
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy

    st = Study.load(study)
    d, seed = st.draw(scenario, draw), st.seed(draw, 0)
    dem = _dem(d["prior"]["terrain"])
    leg = LegSampler(dem, st.spec["site"], st.leg(scenario)).sample(np.random.default_rng(seed))
    with tempfile.TemporaryDirectory() as tmp:
        rover, prior = _files(tmp, {"draw": d})
        env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior, max_episode_s=limit_s), dem=dem)
        obs, _ = env.reset(seed=seed, options={"centre": leg["centre"], "goal": leg["goal"]})
    points, policy, over, track = [*via, tuple(env.goal)], load_policy("planner"), False, []
    start_episode(policy)
    while not over:
        g = env._tsim.sim.snapshot()[0]
        x, y = g.root_pos[:2]
        while len(points) > 1 and math.dist((x, y), points[0]) < 0.8:
            points.pop(0)
        obs, _, term, cut, info = env.step(choose_action(policy, env, obs) if planner else follow(x, y, g.yaw, points[0]))
        over = term or cut
        track.append([round(float(x), 1), round(float(y), 1)])
    env.close()
    return {"scenario": scenario, "draw": draw, "seed": seed, "driver": "planner" if planner else "knows the way (diagnosis only)", "limit_s": limit_s,
            "outcome": info["outcome"], "fault": info["safety_fault"], "time_s": round(env.t, 1), "path_m": round(info["path_length_m"], 1), "left_m": round(info["distance"], 1),
            "goal": [round(float(v), 1) for v in env.goal], "friction": round(env.scene.ground_friction, 2), "every_10_s": track[::50]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--study", default="rover_readiness_v1")
    ap.add_argument("--scenario", default="nominal")
    ap.add_argument("--draw", type=int, required=True)
    ap.add_argument("--via", action="append", default=[], type=lambda s: tuple(float(v) for v in s.split(",")), metavar="X,Y")
    ap.add_argument("--planner", action="store_true")
    ap.add_argument("--limit", type=float, default=150.0, metavar="SECONDS")
    a = ap.parse_args(argv)
    print(json.dumps(run(a.study, a.scenario, a.draw, a.via, a.planner, a.limit)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
