# 09 — Autonomy, safety supervisor and mission

## Command path (all sources)
`source (keyboard | UI | classical | PPO | SAC | hybrid) → SafetySupervisor → actuator command`. The supervisor enforces: speed and acceleration limits, tilt limits (from measured or provisional tip angle with margin), geofence (mission bounds), command timeout (stop if no command for 0.5 s), e-stop latch (requires explicit reset), and records every intervention. No controller may bypass it, and no silent fallback: if a controller fails, the robot stops and the UI says why.

## Classical baseline (G_classical)
- Global: A* or hybrid-A* over a traversability cost map from the pre-mission DTM (slope, roughness) at ≥ 1 m.
- Local: pure pursuit or DWA on the global path, with obstacle cost from LiDAR (not truth).
- Recovery: stop → back off 0.5 m → replan; after 3 failures declare BLOCKED.
- Acceptance: ≥ 50 seeded episodes on the real patch with obstacles; success ≥ 0.8 and Wilson lower bound ≥ 0.65; zero supervisor bypasses.

## Mission (G_mission)
States: IDLE → TRANSIT → SEARCH (lawnmower or frontier over the search polygon) → CONFIRM (approach suspected hotspot, verify with repeated thermal frames) → SAMPLE (deploy probe, simulated) → LOG → next or RETURN_HOME → DONE / ABORTED. Duplicate rejection: hotspot detections within a radius (sensor-footprint-based) merge into one track. Metrics: hotspots found / present (from scenario truth, evaluation only), false positives, time, distance, energy proxy.

## Hybrid (G_hybrid)
Classical global planner + learned local policy, with the supervisor and a learned-policy health monitor (out-of-distribution observation, no progress) that hands control to classical **visibly** in the UI and logs the switch.
