# Goal-by-goal status against the original uploads (2026-12-10)

Checked item by item against Aryan's original files: the V4 kit (`EMBR_Quail_Ridge_V4/`, 26 gates in
`spec/gates.json`, CONSTITUTION, MASTER prompt, knowledge 00-18) and
`EMBR_EXISTING_ROVER_PR_RECOVERY.md` (gates R0-R7, deliverables), plus the V5 requirements
(P1-P15, H1-H16 in CHAT_REQUIREMENTS.md).

**Legend.** BUILT = code exists in this repo and its tests pass in CI (Linux, cloud). PARTIAL = part
built, the rest named. MAC = needs Aryan's Mac, local files or a signed-in tool. BLOCKED = needs
data or a decision that isn't available. **No gate is VERIFIED here:** a gate becomes VERIFIED
only when `harness.py verify` re-runs its checks on the Mac and signs it (CONSTITUTION).

## V4 gates (spec/gates.json of the V4 kit)
| V4 gate | Status | What exists / what is missing |
|---|---|---|
| repo_audit | PARTIAL | Cloud audit of upstream main and PRs 88/90/92 (evidence/R0_source_recovery). Cursor checkout = MAC. |
| research | BUILT | research/SOURCES.md, knowledge base, scene-prior sources. |
| robot_model | BUILT | Existing CAD rover from upstream `embr_local_sim` reused unchanged (P1). Mass/COM provisional. |
| quail_patch | PARTIAL | Real Copernicus GLO-30 terrain patches at Quail Ridge (`embr_twin/geo`). 1 m LiDAR DTM BLOCKED (LidarBC host unreachable). |
| physics | BUILT | Rover on heightfield: flat, 10 deg climb/descent/cross-slope, low traction, collisions (`checks/rover_traces.py`, tests). |
| sensors | BUILT | Upstream IMU, encoders, 2D lidar, thermal; GNSS model + odometry fusion (`rl/estimator.py`); obs are sensor-only (test). |
| safety | BUILT | `rl/safety.py` filters every command in the env, API and viewer. |
| classical | BUILT | Lidar-aware heading controller; Monte Carlo 31/60 on sampled worlds (95% CI 0.39-0.64). |
| geo_reuse | BUILT | `build_dem --bbox --crs --name` imports any single-tile region (mosaics not yet). |
| corridor_visual | PARTIAL | AOI map + 1:50 overview in the viewer. Route line not digitised (waypoints ESTIMATED) = BLOCKED on route source. |
| imagery | BLOCKED | No imagery host reachable from the cloud; needs a licensed orthophoto on the Mac. |
| scenario_lab | BUILT | Versioned, seeded scene priors: terrain error, trees, rocks (movable/anchored), logs, blocked trail, low traction, hotspots, sensor noise. |
| calibration_ready | PARTIAL | Parameter registry + rover presets + `rover_traces` evidence format. Tool to fit to real logs = MAC (needs robot data). |
| api | BUILT | `embr_twin/api/server.py`: /state /scene /terrain /reset /mode /command /estop (test). |
| god_view | PARTIAL | Viser 3D viewer from real MuJoCo state + terrain + objects. Full mission-control dashboard (14_FRONTEND_DESIGN) not built. |
| manual_auto | BUILT | Manual/auto switch and latched e-stop in API and viewer. |
| mission_classical | PARTIAL | Hotspots are sampled and sensed by the upstream thermal model (test). Three-hotspot search/sample/return mission on terrain not wired. |
| duplicate | NOT BUILT | Upstream mission code has its own logic; terrain mission integration pending. |
| demo_release | PARTIAL | Everything runs from the README; no packaged release tag. |
| ppo_flat | PARTIAL | PPO trainer runs (smoke in CI). Competence needs the long run on the Mac. |
| ppo_curriculum | PARTIAL | Domain randomisation via scene priors; no staged curriculum schedule yet. |
| sac | PARTIAL | SAC trainer runs (smoke in CI); fair benchmark = paired Monte Carlo (`montecarlo compare`). |
| hybrid | BUILT (untrained) | `rl/hybrid.py` (learned + classical takeover); needs a trained policy. |
| corridor_drive | BLOCKED | Needs the digitised route and a long-horizon planner over the full corridor. |
| mission_learned | NOT BUILT | Depends on mission_classical + trained policy. |
| full_release | NOT BUILT | Depends on all above. |

## Rover PR recovery (EMBR_EXISTING_ROVER_PR_RECOVERY.md)
| Gate | Status | Notes |
|---|---|---|
| R0 Source recovery | PARTIAL | Cloud: pinned SHAs, PR tests (V5 evidence). Cursor checkout + ancestry diff = MAC (harness agent task). |
| R1 Rover baseline | BUILT (evidence) | 141 upstream tests pass in CI; forward/reverse/turn/brake traces from `checks/rover_traces.py`. Gate needs `harness verify`. |
| R2 Three-room thermal | MAC | PR 88 code is public; recovered run + regression evidence is an agent task (1 marginal test failure known). |
| R3 Teammate changes | MAC | Review of #84/#90/#92 decisions; tests ran clean in cloud for 90/92. |
| R4 Reusable model | PARTIAL | Same upstream robot definition compiles in upstream worlds and on terrain (adapter, tests). Three-room fixture side = R2. |
| R5 Outdoor physics | BUILT (evidence) | Real metric terrain, settlement, climb/descent/cross-slope, collision, traction; reset-only pose writes (test). |
| R6 Outdoor thermal | PARTIAL | Sampled hotspots through the upstream thermal sensor, labelled synthetic; common adapter for recorded/live frames not built. |
| R7 God View parity | PARTIAL | Viewer draws MuJoCo geoms at MuJoCo poses on the physics terrain; replay viewer not built. |
| Deliverables (knowledge/embr/*.md) | BUILT | All six files exist; TWIN_PIPELINE.md added. |

## V5 requirements
P1, P3, P5, P8, P9, P12, P13 (seed), P14 (paired compare) BUILT; P2, P4, P6 (needs trained RL), P7, P10, P11, P15 PARTIAL as above. H1-H16 as in REQUIREMENTS_TRACEABILITY.md (unchanged, DELIVERED).

## What cannot be finished from the cloud, and why
1. ~~Make the repo public~~ done by Aryan (2026-12-10).
2. **1 m LiDAR terrain, orthophoto, route digitising:** LidarBC, NRCan, OpenStreetMap and City GIS hosts are blocked here.
3. **Cursor checkout audit, three-room thermal run, teammate PR decisions (R0/R2/R3):** need the Mac (local files) and Aryan's decisions on which PRs merge.
4. **Real mass, COM, drive topology, friction, sensor noise:** need the physical rover (weigh it, drag test, IMU log).
5. **Long RL training and signed gate verification:** hours of compute and the harness signing key live on the Mac.
6. **macOS CI job:** never got a runner while the repo was private; runs now that it is public (see Actions).
