"""Numbers for gate G_scenarios: each kind of scenario is looked for in the compiled physics, not in its description."""
from __future__ import annotations

import json
import math
import multiprocessing as mp
import tempfile
from pathlib import Path

import mujoco
import numpy as np

from embr_twin.api.models import Scenario, SCHEMA_VERSION
from embr_twin.api.recording import world_sha
from embr_twin.api.scenarios import ScenarioError, ScenarioStore, World, validate
from embr_twin.forecast.study import Study
from embr_twin.forecast.tasks import _files
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

STUDY, DRAWS = "quail_ridge_v1", 6
ROCK = {"kind": "rock", "x": 5.0, "y": 1.0, "size_m": 0.6}
LOG = {"kind": "log", "x": 6.0, "y": -4.0, "size_m": 0.3, "length_m": 3.0, "yaw_deg": 20.0}
SPOT = {"x": -4.0, "y": 3.0, "peak_c": 200.0, "sigma_m": 0.3}


def scenario(**change) -> Scenario:
    """The built-in drive with changes, checked the way the dashboard checks one."""
    base = ScenarioStore(Path(tempfile.gettempdir())).get("quail-drive").model_dump()
    s = Scenario(**{**base, "id": "gate-check", "version": 1, "schema_version": SCHEMA_VERSION, **change})
    validate(s)
    return s


def build(s: Scenario, seed: int) -> QuailRidgeNavEnv:
    w = World.of(s, Path(tempfile.gettempdir()) / "embr-gate-priors")
    env = QuailRidgeNavEnv(w.config(0.2))
    env.reset(seed=seed, options=w.reset_options(env.dem, seed))
    return env


def geoms(env, prefix: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Solid objects of one kind in the compiled model: name -> (place, size)."""
    m, d = env._tsim.sim.model, env._tsim.sim.data
    out = {}
    for g in range(m.ngeom):
        n = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
        if n.startswith(prefix) and m.geom_contype[g]:
            out[n] = (d.geom_xpos[g].copy(), m.geom_size[g].copy())
    return out


def drawn(study: Study, name: str, k: int) -> dict:
    """One outer draw of a forecast scenario, measured in the compiled world."""
    seed = study.seed(k, 0)
    from embr_twin.forecast.site import LegSampler
    from embr_twin.geo.dem import DEM

    d = study.draw(name, k)
    dem = DEM.load(name=d["prior"]["terrain"])
    leg = LegSampler(dem, study.spec["site"], study.leg(name)).sample(np.random.default_rng(seed))
    with tempfile.TemporaryDirectory() as tmp:
        rover, prior = _files(tmp, {"draw": d})
        env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior), dem=dem)
        env.reset(seed=seed, options={"centre": leg["centre"], "goal": leg["goal"]})
        m, sim = env._tsim.sim.model, env._tsim
        way = np.array(leg["goal"]) / np.linalg.norm(leg["goal"])
        across = 0
        for p, size in geoms(env, "obs_log").values():
            along = float(p[:2] @ way)
            across += 0 < along < np.linalg.norm(leg["goal"]) and abs(float(p[0] * way[1] - p[1] * way[0])) < size[1]
        out = {"friction": float(m.geom_friction[sim._gid][0]), "rocks": len(geoms(env, "obs_rock")), "logs": len(geoms(env, "obs_log")),
               "logs_across_the_way": across, "slope_deg": leg["area_slope_deg"], "gnss_sigma_m": env.gnss.sigma,
               "mass_kg": float(m.body_mass[sorted(sim._rover_bodies)].sum()), "wheel_torque_nm": sim.params.max_wheel_torque}
        env.close()
    return out


CHANGES = {"slippery": ("friction", -1), "steep": ("slope_deg", 1), "deadfall": ("logs", 1), "blocked_trail": ("logs_across_the_way", 1),
           "poor_gps": ("gnss_sigma_m", 1), "weak_drive": ("wheel_torque_nm", -1), "extra_payload": ("mass_kg", 1)}


def _case(job) -> dict:
    return drawn(Study.load(STUDY), *job)


def forecast_types() -> dict[str, dict]:
    """Every scenario of the study against the normal one on the same draws: does the thing it is named after differ?"""
    jobs = [(sc, k) for sc in ("nominal", *CHANGES) for k in range(DRAWS)]
    with mp.get_context("spawn").Pool(min(mp.cpu_count() or 1, 8)) as pool:
        rows = dict(zip(jobs, pool.map(_case, jobs, chunksize=2)))
    out = {}
    for sc, (what, sign) in CHANGES.items():
        a, b = (np.array([rows[s, k][what] for k in range(DRAWS)], dtype=float) for s in (sc, "nominal"))
        out[sc] = {"looks_at": what, "normal": float(b.mean()), "scenario": float(a.mean()), "present": bool(sign * (a.mean() - b.mean()) > 0 and (sign * (a - b) >= 0).mean() >= 0.8)}
    return out


def placed_types() -> dict[str, dict]:
    """Things a person puts in the world themselves must stand where they were put, on the ground."""
    env = build(scenario(obstacles=[ROCK, LOG], hotspots=[SPOT]), 3_000_000)
    truth, out = env.scene.truth, {}
    for kind, o in (("rockfall", ROCK), ("log", LOG)):
        name, (p, _) = min(geoms(env, f"obs_{o['kind']}").items(), key=lambda q: math.dist(q[1][0][:2], (o["x"], o["y"])))
        gap = math.dist(p[:2], (o["x"], o["y"]))
        out[kind] = {"geom": name, "offset_m": gap, "present": gap < 0.01 and abs(p[2] - truth.height_local(*p[:2])) < o["size_m"]}
    src = [q for q in env._tsim.sim.thermal.sources if math.dist((q.x, q.y), (SPOT["x"], SPOT["y"])) < 1e-9]
    out["hotspot"] = {"peak_c": src[0].peak_c if src else None, "present": len(src) == 1 and src[0].peak_c == SPOT["peak_c"]}
    env.close()
    return out


BAD = {"a rock on the start": {"obstacles": [{**ROCK, "x": 0.3, "y": 0.0}]}, "a log across the start": {"obstacles": [{**LOG, "x": 0.0, "y": 0.5, "yaw_deg": 0.0}]},
       "an obstacle outside the ground": {"obstacles": [{**ROCK, "x": 60.0}]}, "a goal outside the ground": {"goal": {"mode": "fixed", "x": 55.0, "y": 0.0}},
       "a goal inside a rock": {"goal": {"mode": "fixed", "x": 5.0, "y": 1.0}, "obstacles": [ROCK]},
       "a start outside the terrain": {"start": {"mode": "fixed", "E": 0.0, "N": 0.0}},
       "negative friction": {"random_parameters": [{"name": "ground.friction", "distribution": "fixed", "value": -0.1, "source": "gate check"}]}}


def rejected() -> dict[str, str | None]:
    """Why each impossible world is refused, or None where it is let through."""
    out = {}
    for name, change in BAD.items():
        try:
            scenario(**change)
            out[name] = None
        except (ScenarioError, ValueError) as e:
            out[name] = str(e).splitlines()[0]
    return out


def _sha(seed: int) -> str:
    env = build(scenario(obstacles=[ROCK]), seed)
    sha = world_sha(env)
    env.close()
    return sha


def reproducible() -> dict:
    """The same scenario and seed in two processes, and another seed."""
    with mp.get_context("spawn").Pool(3, maxtasksperchild=1) as pool:
        a, b, c = pool.map(_sha, [3_000_001, 3_000_001, 3_000_002], chunksize=1)
    return {"same_seed_same_world": a == b, "other_seed_other_world": a != c}


def measure() -> dict:
    types, no, again = {**placed_types(), **forecast_types()}, rejected(), reproducible()
    return {"scenario_types": sum(t["present"] for t in types.values()), "invalid_spawn_rejected": all(no.values()), "seed_reproducible": all(again.values()),
            "details": {"types": json.loads(json.dumps(types, default=float)), "refusals": no, **again, "study": STUDY, "draws": DRAWS}}
