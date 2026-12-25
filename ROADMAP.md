# EMBR roadmap: what's next

Where things stand: [embr_harness/requirements/GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md)
(every V4 gate and R0-R7, item by item). The original inputs this was built from are in
[docs/original_inputs/](docs/original_inputs/) (V4 kit + existing-rover PR recovery plan).

Order matters: each phase unblocks the next. "Needs" says what has to come from outside the code.

## Phase 1: on the Mac mini M2 (this week)
| Step | Command / action | Needs | Closes |
|---|---|---|---|
| 1. Install kit into the rover checkout | `python3 install_v5.py --repo ~/code/EMBR-AutoBot --apply` | Cursor checkout path | setup |
| 2. Run all tests there | `embr_harness/ci_check.sh` and `python -m pytest embr_twin/tests` | `pip install -r embr_twin/requirements.txt` | sanity |
| 3. First harness session | `claude --agent embr-chief` (R0 source recovery: Cursor checkout vs main vs PRs 13/84/88/90/92) | Claude Code signed in | R0 |
| 4. Full RL training | `caffeinate -i python -m embr_twin.rl.pipeline --recipe quail_ridge`, stoppable; read `embr_harness/state/handoffs/2026-12-24_policy_training.md` first | hours of Mac time (untimed; `--recipe proof` first) | ppo_flat, rl_curriculum |
| 5. Fair comparison | `python -m embr_twin.montecarlo compare` (policy vs baseline, paired seeds) | trained `model.zip` | P14, hybrid |
| 6. Sign gates | `harness.py verify <gate>` for R1, R5 and the BUILT gates | harness signing key (Mac only) | VERIFIED status |

## Phase 2: real rover numbers (team)
| Step | Needs | Closes |
|---|---|---|
| Weigh the rover, find COM (until then: ranges from the CAD in `rover/budgets/embr_cad_v1.json`; replace an entry when a part is weighed), confirm drive topology (4WD? skid?) | the physical rover | robot_model, calibration_ready |
| Confirm motor + gearbox (Maxon EC-i52 + GPX52 21:1 preset exists) | BOM | drivetrain preset |
| Drag/slope test for friction, IMU + encoder log at rest and driving | rover + a slope | sensor noise and friction priors |
| Replace the proportional-only wheel loop with PI (sags uphill now) | decision from the team | physics on slopes |
Then: `python -m embr_twin.checks.rover_traces` on sim vs the real log, and update the presets.

## Phase 3: real Quail Ridge data
| Step | Needs | Closes |
|---|---|---|
| ~~1 m lidar DTM~~ done 2026-12-22 (NRCan HRDEM, `geo/import_terrain.py`). Left: check the vertical datum against a benchmark | one surveyed point | quail_patch |
| ~~Digitise the Upper Cascades → Pine Trail → Quail Ridge route~~ done 2026-12-24 from OpenStreetMap (`geo/routes/quail_ridge.json`). Left: check it against a GPS walk | a GPS track | corridor_visual, waypoints no longer ESTIMATED |
| Licensed orthophoto for textures | City of Kelowna / BC imagery licence | imagery |
| Field notes or photos for tree/rock density (tighten `scene/priors/quail_ridge_v0.json`) | one site walk | scenario_lab realism |

## Phase 4: missions and the God View
| Step | Builds on | Closes |
|---|---|---|
| Three-room thermal recovery (PR 88) and teammate PR decisions (84/90/92) | Phase 1 step 3, team decisions on what merges | R2, R3 |
| Improve the three-hotspot mission (built 2026-12-22, `mission/`): GNSS model, wider lidar or a slip sensor | real receiver data (Q14) | mission_classical, duplicate |
| Long-horizon planner along the digitised corridor | Phase 3 route | corridor_drive |
| Mission-control dashboard (14_FRONTEND_DESIGN) on top of `embr_twin/api` | API exists | god_view, R7 replay |
| Learned mission with the hybrid policy | trained policy + classical mission | mission_learned |

## Phase 5: release
Tag a release, `run_demo.sh`, packaged demo on the Mac (16_RELEASE_AND_MAC) → demo_release, full_release.

## Open questions for the team
Kept in [embr_harness/requirements/UNRESOLVED_QUESTIONS.md](embr_harness/requirements/UNRESOLVED_QUESTIONS.md):
real mass/COM/drive topology, route source, Cursor checkout path, and which PRs merge.

## Not yet modelled (from the original brief, sections 12 and 14)
Sensor latency, actuator delay, COM shift, soil types beyond a friction coefficient,
battery, and a spatial risk heatmap. Each needs a measured basis before it goes into
`embr_twin/scene/priors/` (add it with `dist`, `basis` and `estimate_by` like the others).
