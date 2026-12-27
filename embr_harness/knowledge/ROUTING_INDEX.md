# Knowledge routing index — load only what the task needs

Layer 0 (always, via CLAUDE.md): constitution. Layer 1 (session start): `state/NEXT_PROMPT_CONTEXT.md`, `harness status --brief`, this index. Layer 2: the documents below for the gate in hand. Layer 3: `research/SOURCES.md` and `research/snapshots/` (download with `research/fetch_snapshots.py`) only when a detail must be checked.

| Working on | Load | Skill |
|---|---|---|
| Orientation, scope, what exists | 00_OVERVIEW | — |
| Agent roles, delegation, loop behaviour | 01_AGENT_ARCHITECTURE, 02_AUTONOMOUS_LOOP | embr-task-packet, embr-evidence |
| R0–R3, PRs, existing rover | embr/PR_SOURCE_AUDIT, embr/ROVER_MODEL_RECOVERY, embr/TEAMMATE_CHANGE_RECONCILIATION, embr/THREE_ROOM_THERMAL_BASELINE | embr-repo-recovery |
| G_registry, any physical parameter | embr/MANUFACTURING_PARAMETER_REGISTRY, 06_MECHANICAL_AND_PHYSICS | embr-mujoco-model |
| G_geo_aoi, datasets, licences | 04_GEOGRAPHY_AND_DATA, embr/QUAIL_RIDGE_MODEL_INTEGRATION | embr-terrain-import |
| G_terrain_patch/reuse, G_corridor_*, G_imagery, G_frame_parity | 05_TERRAIN_NORMALIZATION, 04_GEOGRAPHY_AND_DATA | embr-terrain-import |
| G_robot_reusable, G_physics_terrain | 07_MUJOCO_SIMULATION, 06_MECHANICAL_AND_PHYSICS | embr-mujoco-model |
| G_sensors, G_safety | 08_SENSORS, 09_AUTONOMY_AND_MISSION | embr-mujoco-model |
| G_classical, G_mission, G_hybrid | 09_AUTONOMY_AND_MISSION | — |
| G_ppo_flat, G_sac, G_rl_curriculum | 10_RL | embr-rl-diagnose |
| G_scenarios, G_montecarlo, G_replay_compare | 11_MONTE_CARLO | embr-monte-carlo |
| G_calibration_ready | 12_CALIBRATION | embr-calibration |
| G_api | 13_BACKEND_API | — |
| G_frontend, G_manual_override | 14_FRONTEND_DESIGN, 13_BACKEND_API | embr-frontend-review |
| Gate definitions, adding/changing criteria | 15_VERIFICATION_GATES | embr-evidence |
| Install, run, performance on the Mac | 16_MAC_M2_OPERATIONS | — |
| Real terrain sim, RL training, visuals (`embr_twin/`) | embr/TWIN_PIPELINE, 05_TERRAIN_NORMALIZATION, 10_RL | embr-terrain-import, embr-rl-diagnose |
| History and open questions | requirements/PREVIOUS_DECISIONS, KNOWN_FAILURES, UNRESOLVED_QUESTIONS | — |

Persistent knowledge lives in these files and in git. The model does not learn between sessions; nothing here retrains it. Improving the system means improving these files, the tests and the gates.

**Paths:** the twin's code is in `embr_twin/` at the repository root. Where older documents (the constitution's rule 7 included) say `embr_autonomy/twin/src/embr_twin/`, read `embr_twin/`; its reset file is `embr_twin/sim/reset.py`. Acceptance tests stay in `embr_autonomy/twin/tests/acceptance/`, the web app in `embr_autonomy/twin/web/`.
