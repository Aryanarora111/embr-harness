# Requirements traceability (status as of V5 delivery, 2026-12-04)

Status: **DELIVERED** (artifact exists and its tests pass here) · **SPECIFIED** (spec + gate exist; implementation is future work) · **PARTIAL** · **BLOCKED** (needs input).

| Req | V5 artifact(s) | Gate / test | Status |
|---|---|---|---|
| P1 | knowledge/embr/ROVER_MODEL_RECOVERY, agents/builder rules | R1_rover_baseline, G_robot_reusable | SPECIFIED (baseline 141 tests VERIFIED here) |
| P2 | 04_GEOGRAPHY, 05_TERRAIN, reference/terrain_hfield.py | G_geo_aoi, G_terrain_patch, G_terrain_reuse, G_corridor_visual | PARTIAL: reference code + tests DELIVERED; data and AOI BLOCKED (hosts unreachable from build) |
| P3 | constitution 6, rules/physics-integrity | NO_QPOS forbid_regex in G_robot_reusable, G_physics_terrain | SPECIFIED |
| P4 | 05_TERRAIN, 13_BACKEND_API | G_frame_parity; reference test three mapping | SPECIFIED (mapping VERIFIED) |
| P5 | 08_SENSORS | G_sensors, NO_ORACLE checks | SPECIFIED |
| P6 | 09_AUTONOMY, 10_RL | G_safety, G_classical, G_ppo_flat, G_sac, G_hybrid, G_manual_override | SPECIFIED |
| P7 | 09_AUTONOMY | G_mission | SPECIFIED |
| P8 | 11_MONTE_CARLO | G_scenarios | SPECIFIED |
| P9 | 11_MONTE_CARLO, reference/stats.py | G_montecarlo; stats tests vs SciPy | PARTIAL: stats DELIVERED |
| P10 | 12_CALIBRATION, skill embr-calibration | G_calibration_ready | SPECIFIED |
| P11 | 14_FRONTEND_DESIGN, rules/frontend-truth | G_frontend | SPECIFIED |
| P12 | 13_BACKEND_API | G_api | SPECIFIED |
| P13 | spec/parameter_registry.seed.json, embr/MANUFACTURING_PARAMETER_REGISTRY | G_registry | PARTIAL: seed DELIVERED (62 params, 17 null) |
| P14 | 11_MONTE_CARLO | G_replay_compare | SPECIFIED |
| P15 | embr/THREE_ROOM_THERMAL_BASELINE, TEAMMATE_CHANGE_RECONCILIATION | R2, R3 | SPECIFIED (PR test results VERIFIED here) |
| H1 | audit/V4_AUDIT.md | — | DELIVERED |
| H2 | research/SOURCES.md | — | DELIVERED (blocked sources listed) |
| H3 | .claude/agents/*.md, 01_AGENT_ARCHITECTURE | `harness validate` | DELIVERED |
| H4 | harnesslib/loop.py, 02_AUTONOMOUS_LOOP | test_harness loop tests (fake claude) | DELIVERED (not run against real Claude Code) |
| H5 | harnesslib/checker.py, signing.py | forged-record and reopen tests | DELIVERED |
| H6 | spec/gates.json, harnesslib/tasks.py | spec + ledger tests | DELIVERED |
| H7 | `harness exp add/check` | experiment memory test | DELIVERED |
| H8 | knowledge/ROUTING_INDEX + layers | — | DELIVERED |
| H9 | requirements/*.md | — | DELIVERED |
| H10 | install_v5.py, harness.py (env, audit, validate, status, check, verify, loop, recover, job), schemas, templates, fixtures | tests/test_harness.py (28), test_installer_and_schemas.py (9), reference tests (8) | DELIVERED |
| H11 | roadmap/*.md, audit/*.md | — | DELIVERED |
| H12 | README_START_HERE.md, 16_MAC_M2_OPERATIONS | — | DELIVERED (not executed on a Mac) |
| H13 | .claude/settings.json, loop refuses bypassPermissions | loop test | DELIVERED |
| H14 | loop limit detection, 02 doc | limit test | DELIVERED |
| H15 | 00_OVERVIEW, FINAL review | — | DELIVERED |
| H16 | installer refuses overwrite, dry-run default; no pushes made | installer test | DELIVERED |

## Update 2026-12-10 (embr_twin)
Built and CI-tested in the cloud, see `GOALS_STATUS.md` for the item-by-item table:
P2 real terrain + any-region importer (PARTIAL: LiDAR/route BLOCKED), P3 reset-only pose writes,
P4 shared terrain in physics/viewer/API, P5 sensor-only observations (GNSS+odometry, IMU, lidar),
P6 classical/PPO/SAC/hybrid + safety supervisor (RL untrained), P8 seeded scene priors,
P9 Monte Carlo with Wilson intervals and tercile sensitivity, P11 PARTIAL (Viser viewer),
P12 local API with manual mode and e-stop, P14 paired comparison (McNemar).
