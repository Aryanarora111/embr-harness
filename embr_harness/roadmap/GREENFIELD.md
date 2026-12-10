# Greenfield roadmap (only if the existing simulator cannot be used)

Use this only if the person decides not to build on `embr_local_sim` (for example, the team replaces it). The constitution's rule "reuse the existing rover" would then be changed by the person, not by an agent.

1. **Robot from CAD:** export the Onshape/SolidWorks model to STEP; derive collision primitives (base plate box, track modules as boxes + idler cylinders), visual meshes decimated; masses/inertias from CAD mass properties validated by C1–C3.
2. **Minimal MJCF:** floating base, four driven joints with motor+gear actuators, fixed timestep 0.001, implicitfast, pyramidal cone; flat-ground tests (forward/reverse/turn/brake) as R1-equivalent gate.
3. **Then follow the continuation roadmap from phase 3** with the same gates; replace R0–R3 by "G_robot_greenfield" acceptance tests that mirror R1's metrics.
4. Expect 5–10 extra sessions before reaching phase 3 parity, plus CAD export work by the team.

Recommendation: do not go greenfield. Upstream main already has 141 passing tests, real-scale CAD geometry and four morphologies.
