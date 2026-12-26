"""What is being forecast. Each task turns one case (a rover, a world, a seed) into one result row.

This is the only forecast module that knows the simulator and the autonomy. To forecast something new,
add a function with the same signature to TASKS. Rows need `outcome`; `success` means it worked.
"""
from __future__ import annotations

import json
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np


@lru_cache(maxsize=2)
def _dem(name: str):
    from embr_twin.geo.dem import DEM

    return DEM.load(name=name)


def _files(folder: str, case: dict[str, Any]) -> tuple[str, str]:
    """Rover and world as files: the interface every simulator entry point already accepts."""
    rover, prior = Path(folder) / "rover.json", Path(folder) / "prior.json"
    rover.write_text(json.dumps(case["draw"]["rover"]))
    prior.write_text(json.dumps(case["draw"]["prior"]))
    return str(rover), str(prior)


def drive(case: dict[str, Any]) -> dict[str, Any]:
    """One autonomous leg to a chosen point, sensors only."""
    from embr_twin.autonomy.view import choose_action, start_episode
    from embr_twin.forecast.site import LegSampler
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy

    dem = _dem(case["draw"]["prior"]["terrain"])
    leg = LegSampler(dem, case["site"], case["leg"]).sample(np.random.default_rng(case["seed"]))
    with tempfile.TemporaryDirectory() as tmp:
        rover, prior = _files(tmp, case)
        env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior), dem=dem)
        _, info = env.reset(seed=case["seed"], options={"centre": leg["centre"], "goal": leg["goal"]})
        policy = load_policy(case["policy"])
        start_episode(policy)
        obs, over, touched, reach = env._obs(), False, set(), 0.0
        start = np.array(env._tsim.sim.snapshot()[0].root_pos[:2])
        while not over:
            obs, _, term, trunc, step = env.step(choose_action(policy, env, obs))
            touched.update(n.rstrip("0123456789")[4:] for n in step["obstacle_contacts"])
            reach = max(reach, float(np.linalg.norm(np.array(env._tsim.sim.snapshot()[0].root_pos[:2]) - start)))
            over = term or trunc
        env.close()
    # Out of time and no longer getting closer: pinned near the start, or driving around without progress.
    no_progress = "could_not_move" if reach < 1.0 else "no_progress"
    outcome = {"timeout": no_progress if step["stuck"] else "timeout", "invalid_start": "slid_at_start"}.get(step["outcome"], step["outcome"])
    if step["outcome"] == "invalid_start" and info["start"]["status"] != "sliding":
        outcome = "bad_start"  # put down on a rock or a tree: the scenario is void, not the rover
    s = info["scene"]
    return {"outcome": outcome, "time_s": step["sim_time"], "path_m": step["path_length_m"], "left_m": step["distance"], "reach_m": reach,
            "collision": step["contact_steps"] > 0, "touched": sorted(touched), "max_tilt_deg": float(np.degrees(step["max_tilt_rad"])),
            "got_stuck": bool(step["stuck"]), "position_error_m": step["odometry_error_m"], "energy_wh": step["energy_wh"],
            "place": {**{k: leg[k] for k in ("area_slope_deg", "leg_m", "climb_m")}, "centre_E": leg["centre"][0],
                      "centre_N": leg["centre"][1], "goal_x": leg["goal"][0], "goal_y": leg["goal"][1],
                      "friction_here": s["ground_friction"], "trees_per_ha": s["tree_density_per_ha"], "rocks": s["n_rocks"],
                      "logs": s["n_logs"], **{k: s[k] for k in ("snow_depth_m", "snow_resistance") if k in s}}}


def mission(case: dict[str, Any]) -> dict[str, Any]:
    """A blind search for hot spots and the way home, judged by eval/mission.py."""
    from embr_twin.eval.mission import run_one

    with tempfile.TemporaryDirectory() as tmp:
        rover, prior = _files(tmp, case)
        r = run_one(case["seed"], n_hotspots=case.get("hotspots", 3), rover=rover, prior=prior)
    if not r["start"]["valid"]:
        outcome = "slid_at_start" if r["start"]["status"] == "sliding" else "bad_start"
    elif r["success"]:
        outcome = "success"
    else:
        outcome = "leaned" if r["goals_met"] else "not_home" if not r["home_reached"] else "missed_hotspot" if r["missed"] else "wrong_report"
    return {"outcome": outcome, "time_s": r["time_s"], "path_m": r["path_length_m"], "collision": r["contact_steps"] > 0,
            "longest_contact_s": r["longest_contact_s"], "home_error_m": r["home_error_m"], "got_stuck": bool(r["stuck"]), "found": r["unique_hotspots"], "hotspots": r["hotspots"], "coverage": r["coverage"],
            "home": r["home_reached"], "reason": r["reason"], "place": {"trees_per_ha": r["scene"]["tree_density_per_ha"],
            "friction_here": r["scene"]["ground_friction"], "logs": r["scene"]["n_logs"], "rocks": r["scene"]["n_rocks"]}}


TASKS = {"drive": drive, "mission": mission}
