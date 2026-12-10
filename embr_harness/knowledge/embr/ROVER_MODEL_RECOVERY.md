# Existing rover model (`embr_local_sim`) — what is there and what it assumes

All facts SOURCE-REPORTED from upstream main `b5c751fd…` unless marked VERIFIED (re-run here).

## Package
- Path `embr_autonomy/simulation/mujoco`, package `embr_local_sim`, Python 3.12/3.13, pins `mujoco==3.17.0` (and `<4`), `numpy==2.5.4`, `viser==1.1.1`.
- Modules: physics.py (simulator, reset), model.py / body.py / cad_rover.py / cad_model.py (MJCF builders), articulated.py, suspension.py, track_approx.py, terrain.py, worlds.py, scenarios.py, sensors.py, lidar.py (mj_ray), thermal.py, observation.py, autonomy.py, planners/, policy.py, supervisor.py, mission.py, probe.py, capstan.py, metrics.py, replay.py, viewer.py (Viser), ros_adapter.py, cli.py.
- Morphologies: `tracks`, `wheels`, `articulated`, `cad`. Drive frame: +X forward, +Y left. Root body `root`. Wheel joints `front_left_maxon`, `front_right_maxon`, `rear_left_maxon`, `rear_right_maxon` (types.py).
- Physics options: integrator implicitfast, pyramidal cone, timestep 0.001 s, contact solref 0.004/0.008.
- `qpos` written only in reset (physics.py ≈ lines 276–282) — a good property to keep.

## Scale: proxies vs CAD (important)
| Quantity | Proxy morphologies | `cad` morphology (from `cad_geometry.json`) |
|---|---|---|
| Wheel/idler radius | 0.03 m | 0.0890 m |
| Track separation | small desk-scale | 0.876 m |
| Wheelbase | small | 1.192 m |
| Chassis mass | 0.20 kg (ASSUMED) | 4.0 kg (ASSUMED) |
| Drive torque | 0.020 N·m (ASSUMED) | 0.5 N·m (ASSUMED) |

The CAD geometry is a real-scale rover (base plate 0.508 × 0.706 m). A 4 kg chassis with four 0.75 kg motors and four 0.70 kg gearheads alone (≈ 5.8 kg of drive parts) is not plausible; total mass is UNKNOWN and must be measured. The `cad` contact model is base plate + four idler cylinders; the mesh is visual only. Tracks are approximated, not simulated as links.

## VERIFIED runs here (Linux, Py 3.12, MuJoCo 3.17.0)
- Suite: 141 passed in 65 s.
- Headless: basic/wheels 200 steps dx 0.682 m; grove/tracks 80 steps dx 0.171 m; basic/cad 200 steps dx 0.768 m; all finite.

## Gaps the twin must close (registry nulls)
Total mass, COM, inertia; drive topology (which wheels are sprockets); sprocket pitch radius; track pitch/grousers; ground friction and rolling resistance; ESCON2 current limit; LiDAR/IMU models and mounts; thermal camera mount; probe stroke (CAD shows rail + leadscrew, sim uses a hinge boom); battery capacity; whether pitch pods exist (sim proposal only).

## How the twin extends it (DESIGN)
`embr_autonomy/twin/src/embr_twin/world/robot.py` builds the MJCF by calling the upstream `cad` builder, then applies registry values (mass/inertia when known, otherwise a declared provisional set with a visible PROVISIONAL label) and attaches to any world (indoor rooms, terrain patch, corridor). It never copies the upstream code.
