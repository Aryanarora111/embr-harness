# 07 — MuJoCo simulation design for the twin

## Versions
Upstream pins `mujoco==3.17.0` and `<4`. PyPI's latest on 2026-12-04 is 4.1.0. **Stay on 3.17.0** until a dedicated task runs the upstream suite and the twin tests on 4.x and records the result; a major version can change defaults.

## Structure (DESIGN, package `embr_autonomy/twin/src/embr_twin/`)
| Module | Responsibility |
|---|---|
| `registry/` | load/validate `registry/parameters.json`; provenance; `to_si` |
| `world/robot.py` | build rover MJCF from upstream `cad` builder + registry; collision vs visual separation |
| `world/worlds.py` | compose robot + world (indoor rooms, terrain patch, corridor tile) |
| `world/reset.py` | the only place allowed to write `qpos/qvel` (spawn on terrain, scenario reset) |
| `geo/` | terrain artifacts (see 05) |
| `sim/runner.py` | step loop at fixed timestep; control at 50 Hz (decimation 20 at dt 0.001); deterministic seeding |
| `sensors/` | thermal, lidar, IMU, encoders, GNSS-like position with noise and latency (see 08) |
| `control/` | safety supervisor, manual, classical, policy adapters |
| `mission/` | MissionView, mission state machine |
| `scenario/`, `montecarlo/`, `calibration/`, `api/`, `eval/` | see their docs |

## Simulation rules
1. Motion only from actuators and contacts. Actuators model motor + gearhead: torque command clipped by current limit × kt × ratio × η and by gear limits; speed-dependent torque from the motor line (no-load speed, stall torque). Unknown limits use a declared provisional set shown in the UI as PROVISIONAL.
2. Spawning on terrain: compute footprint height from the terrain artifact, place the robot 0.05 m above, let it settle ≥ 1 s of sim time before the episode clock starts.
3. Determinism: same seed + same commit + same platform ⇒ same trajectory to 1e-9 for 10 s (test). Across platforms (Linux vs macOS ARM) expect small floating differences; compare metrics with tolerances, not trajectories.
4. Energy and stability checks per episode: finite state, no penetration deeper than 0.02 m, no joint speeds beyond motor max; flagged episodes are outcomes (`SIM_INVALID`), not dropped.
5. Contact budget: log max contacts per step; warn above 80% of `nconmax`.

## Real-time on the M2
Upstream headless 200 steps at 0.001 s ran far faster than real time on Linux; a 1 m DTM patch of 200 × 200 m adds a 201 × 201 heightfield (≈ 40k vertices), which is cheap for MuJoCo. Measure: target ≥ 5× real time headless for Monte Carlo, ≥ 1× with the UI streaming at 30 Hz.
