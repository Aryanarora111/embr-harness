---
name: embr-mujoco-model
description: Extend the existing embr_local_sim rover model (morphologies, actuators, contacts, sensors, parameters) without replacing it. Use for G_robot_reusable, G_physics_terrain, G_sensors, G_safety.
when_to_use: Editing MJCF, actuators, contact parameters, robot parameters or sensor models.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/07_MUJOCO_SIMULATION.md`, `06_MECHANICAL_AND_PHYSICS.md`, `embr/ROVER_MODEL_RECOVERY.md`.
- Source of truth: `embr_autonomy/simulation/mujoco/src/embr_local_sim` (types.py WHEEL_JOINTS, ROOT_BODY "root", drive frame +X forward +Y left) and `cad_geometry.json`. Wrap, do not fork.
- Parameters come from `embr_autonomy/twin/registry/parameters.json` (seeded from `embr_harness/spec/parameter_registry.seed.json`). Unknown values stay null; the model build must say which assumed defaults it used.
- Validate inertia (`reference/mechanics.py: inertia_valid`), keep solref time constant ≥ 2 × timestep (timestep 0.001 upstream), integrator implicitfast, pyramidal cone unless a test shows otherwise.
- Collision geometry (base plate + idler cylinders or track proxies) stays separate from visual meshes.
- After every change: upstream suite, `harness check R1_rover_baseline`, and the gate you are on.
