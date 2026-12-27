"""Numbers for gate G_robot_reusable: one rover definition, compiled into an indoor world of the rover team and into real terrain."""
from __future__ import annotations

import mujoco
import numpy as np

from embr_local_sim.model import RobotParams
from embr_local_sim.physics import Simulator
from embr_local_sim.types import ROOT_BODY
from embr_local_sim.worlds import prepare_world

from embr_twin import defaults
from embr_twin.checks import fixtures
from embr_twin.geo.dem import DEM
from embr_twin.rover.budget import RoverBudget
from embr_twin.scene.priors import ScenePrior
from embr_twin.sim.terrain_sim import TerrainSim, _subtree
from embr_twin.sim.upstream_adapter import param_overrides, rover_body

INDOOR = "wall"  # the rover team's flat room with a wall


def indoor(rover) -> Simulator:
    with param_overrides(rover.param_overrides()), rover_body(rover.chassis_mass_kg, rover.inertial, rover.wheel_drag_nm, rover.friction_impratio):
        return Simulator(RobotParams(morphology=rover.morphology), prepare_world(INDOOR, 1, rover.morphology), seed=1)


def terrain(rover) -> Simulator:
    dem = DEM.load(name=ScenePrior.load(defaults.PRIOR).spec["terrain"])
    w, s, e, n = dem.bounds_EN()
    return TerrainSim(dem.patch((w + e) / 2, (s + n) / 2), rover=rover).sim


def names(m, kind: int, count: int) -> list[str]:
    return [mujoco.mj_id2name(m, kind, i) or "" for i in range(count)]


def rover_facts(sim: Simulator) -> dict:
    """What the compiled model says about the rover alone: actuators, bodies, masses, tensors, sensor places."""
    m = sim.model
    bodies = sorted(_subtree(m, int(m.body(ROOT_BODY).id)))
    label = names(m, mujoco.mjtObj.mjOBJ_BODY, m.nbody)
    return {"actuators": names(m, mujoco.mjtObj.mjOBJ_ACTUATOR, m.nu), "gear": m.actuator_gear[:, 0].tolist(),
            "torque_limits": m.actuator_ctrlrange.tolist(), "mass": float(m.body_mass[bodies].sum()),
            "bodies": {label[b]: (float(m.body_mass[b]), m.body_inertia[b].tolist(), m.body_ipos[b].tolist()) for b in bodies},
            "sites": {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SITE, i): (label[m.site_bodyid[i]], m.site_pos[i].tolist(), m.site_quat[i].tolist())
                      for i in range(m.nsite) if int(m.site_bodyid[i]) in bodies}}


def defined_mass(rover) -> float:
    """Total mass by the definition itself, without MuJoCo: the chassis and four wheels of the mass budget."""
    facts = RoverBudget.load().nominal().facts
    if rover.name != defaults.ROVER:
        raise ValueError("the mass budget describes the default rover")
    return float(facts["mass_kg"])


def measure() -> dict:
    rover = fixtures.rover()
    built, errors = {}, {}
    for name, make in (("indoor", indoor), ("terrain", terrain)):
        try:
            sim = make(rover)
            sim.run_for(0.5)
            if not sim.finite():
                raise RuntimeError("the state is not finite after half a second")
            built[name] = rover_facts(sim)
        except Exception as e:  # noqa: BLE001 - a world that does not compile is the finding
            errors[name] = f"{type(e).__name__}: {e}"
    both = len(built) == 2
    a, b = (built["indoor"], built["terrain"]) if both else ({}, {})
    want = defined_mass(rover)
    same = both and a["sites"].keys() == b["sites"].keys() and all(a["sites"][k][0] == b["sites"][k][0] for k in a["sites"])
    return {"compiles_indoor_fixture": "indoor" in built, "compiles_terrain_world": "terrain" in built,
            "actuator_names_identical": both and a["actuators"] == b["actuators"] and len(a["actuators"]) > 0,
            "registry_mass_rel_err": max(abs(f["mass"] - want) / want for f in built.values()) if both else None,
            "sensor_mount_max_err_m": max(float(np.linalg.norm(np.subtract(a["sites"][k][1], b["sites"][k][1]))) for k in a["sites"]) if same else None,
            "details": {"errors": errors, "indoor_world": INDOOR, "actuators": a.get("actuators"), "sensor_sites": sorted(a.get("sites", {})),
                        "mass_by_definition_kg": want, "mass_in_the_models_kg": {k: v["mass"] for k, v in built.items()},
                        "bodies_identical": both and a["bodies"] == b["bodies"],
                        "note": "The registry itself has no total mass: nobody has weighed the rover. The definition is the mass budget made from the CAD."}}
