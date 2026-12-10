# Continuation roadmap (recommended): from upstream main + open PRs + your Cursor checkout

Effort estimates are rough agent-session counts (1 session ≈ one 60-minute loop iteration), not promises; usage limits decide calendar time.

| Phase | Gates | Work | Needs from people | Est. sessions |
|---|---|---|---|---|
| 0 Install | — | install V5 into a work branch; `harness env/validate`; 1-iteration smoke loop | Mac, Claude Code login | 1 (interactive) |
| 1 Recover | R0, R1 | audit sources on the Mac (incl. Cursor checkout), run upstream suite, write R1 acceptance tests (cad forward/reverse/turn/brake) and freeze | Cursor checkout path (Q1) | 2–3 |
| 2 Reconcile | R2, R3 | PR #88 rooms fixture, overlap decisions for 84/88/90/92 | which PRs will merge (Q8) | 2–4 |
| 3 Registry | G_registry | twin package skeleton, registry loader + validation, provenance in builds | mass/COM/drive data (Q3–Q5) when available | 2 |
| 4 Terrain | G_geo_aoi, G_terrain_patch | AOI manifest, HRDEM/LidarBC download, patch artifact, hfield from reference code | route confirmation (Q9) | 3–5 |
| 5 Robot on terrain | G_robot_reusable, G_physics_terrain | one robot definition in rooms + terrain; climb/descend/cross metrics | — | 3–5 |
| 6 Sensors + safety | G_sensors, G_safety | MissionView, sensor models, supervisor | sensor list (Q6) | 3–4 |
| 7 Autonomy | G_classical, G_mission, G_scenarios | planner, mission FSM, scenario files | probe mechanism (Q7) | 5–8 |
| 8 Forecasting | G_montecarlo, G_replay_compare, G_calibration_ready | campaigns, replay, synthetic calibration | — | 3–5 |
| 9 Interface | G_api, G_frame_parity, G_frontend, G_manual_override | FastAPI, R3F UI per spec | design review by you | 6–10 |
| 10 Demo | G_e2e_launch → G_DEMO | `run_demo.sh --smoke` from clean checkout | your sign-off | 1–2 |
| 11 Learning | G_ppo_flat, G_sac, G_rl_curriculum, G_hybrid | RL per spec | — | 8–15 (training time dominates) |
| 12 Corridor | G_terrain_reuse, G_corridor_visual, G_imagery, G_corridor_drive → G_FULL | tiles, imagery, segment driving | imagery licence (Q12) | 5–8 |

Parallelism: phases 3 and 4 can run alongside 2; 11 can start once G_classical is VERIFIED. Keep one heavy job at a time on the M2.

Calibration on the real robot (12_CALIBRATION C1–C8) can happen any time and makes every later physics gate more meaningful; schedule C1/C2 (mass, COM) first.
