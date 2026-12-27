# Goal-by-goal status against the original uploads (updated 2026-12-26, evening, after a second independent test from a fresh download: `state/handoffs/2026-12-26_independent_test.md`)

Checked item by item against Aryan's original files: the V4 kit (`EMBR_Quail_Ridge_V4/`, 26 gates in
`spec/gates.json`, CONSTITUTION, MASTER prompt, knowledge 00-18) and
`EMBR_EXISTING_ROVER_PR_RECOVERY.md` (gates R0-R7, deliverables), plus the V5 requirements
(P1-P15, H1-H16 in CHAT_REQUIREMENTS.md).

**Legend.** BUILT = code exists in this repo and its tests pass in CI (Linux, cloud). PARTIAL = part
built, the rest named. MAC = needs Aryan's Mac, local files or a signed-in tool. BLOCKED = needs
data or a decision that isn't available. **No gate is VERIFIED here:** a gate becomes VERIFIED
only when `harness.py verify` re-runs its checks on the Mac and signs it (CONSTITUTION).

## Original EMBR goals that are NOT done
Checked against the V4 kit, the PR recovery plan and the V5 briefs. "Run" means the code is there and only computing time is missing.

**Kind** says what each one needs: code, a run, the Mac, the team, the rover or a decision.

| Goal | What is missing | Kind | Where to start |
|---|---|---|---|
| A learned driver that beats the classical one (ppo_curriculum, hybrid) | On flat ground PPO and SAC now drive, three trainings each. On the real ground an idea that beats the planner in a short trial is still missing. Tried: imitation 30 of 88, with practice 16 to 25, more teaching 27; correcting the planner 49 and 50, the planner itself 53. Then the long run, exam and release | code, then run | ROADMAP B4-B6 |
| Learned policy inside a whole mission (mission_learned) | connect the released policy to the search mission and compare | code, after the run | ROADMAP B6 |
| Reliable driving on slippery ground (physics, classical) | the planner now avoids slopes near the grip limit, with little effect (62 of 88 against 61). Friction 0.2 to 0.35 on slopes stays beyond this rover | rover | ROADMAP D |
| Drive the whole corridor without help (corridor_drive) | One continuous trip since 2026-12-26: ground, objects, memory and position carry over. Eight dry trips of 1.18 km needed 1 to 9 helps each, 33 in all (`docs/corridor/pine_trail_dry`). The last driving fix cut helps from 21 to 12 on the four days it was made with, but the gain is not seen on four fresh days | code | ROADMAP B9 |
| Missions with poor GPS | 13 of 15 unseen missions succeed in the last test, 9 of 15 in the one before; when the GPS stays wrong for minutes 8 of 20, then only 2 of 20 on a second set of worlds. No false claim of home | code | ROADMAP A2c |
| Licensed aerial photo on the terrain (imagery) | download host is blocked in the cloud; licence check | person | Q12 |
| Teammate pull requests (R2, R3, R6) | the three-room test, its measurement and the reader for frames of the real heat camera exist (`checks/rooms.py`, `sensors/thermal_frames.py`). Which of PRs 84, 88, 90, 92 merge is the team's decision. The camera's mounting pose is unmeasured | team, rover | `knowledge/embr/` |
| Calibration to the real rover (calibration_ready) | the fit is built and tested on simulated logs (`calibration/fit.py`, within 5%, held-out drives). Needs a log of the real rover | rover | HANDOFF section 6 |
| Signed gates (every gate) | every gate now has its test and, where it needs one, its measurement. 23 of 27 measured gates meet their limits in cloud runs. Not yet: G_rl_curriculum and G_hybrid need a released policy for real ground, G_imagery a photo, and G_frontend 30 frames per second, which needs a graphics chip (19 in the cloud without one). Freezing the tests, the independent verifier and the signature need the Mac | Mac | `state/handoffs/2026-12-26_gate_tests.md` |
| Demo and full release | a tag, after the rows above | person | knowledge/16_MAC_M2_OPERATIONS.md |

## V4 gates (spec/gates.json of the V4 kit)
| V4 gate | Status | What exists / what is missing |
|---|---|---|
| repo_audit | PARTIAL | Cloud audit of upstream main and PRs 88/90/92 (evidence/R0_source_recovery). Cursor checkout = MAC. |
| research | BUILT | research/SOURCES.md, knowledge base, scene-prior sources. |
| robot_model | BUILT | Existing CAD rover from upstream `embr_local_sim` reused unchanged (P1). Mass/COM provisional. |
| quail_patch | BUILT | 1 m NRCan lidar DTM (`hrdem1m`) and Copernicus GLO-30 at Quail Ridge (`embr_twin/geo`). Vertical datum source-reported. |
| physics | BUILT | Rover on heightfield: tilt within 0.1 degrees of the formula, halving the time step changes a drive by 1.4%, trunks stop the rover (G_physics_terrain); traces in `checks/rover_traces.py`. |
| sensors | BUILT | Upstream IMU, encoders, 2D lidar, thermal; GNSS model + odometry fusion (`rl/estimator.py`); obs are sensor-only (test). |
| safety | BUILT | `rl/safety.py` filters every command in the env, API and viewer; sensor faults and e-stop latch (test_authority). |
| classical | BUILT | Local planner on lidar and odometry: 86 of 100 drives on the gate's own worlds (95% interval 78 to 91%, limit 80%, cloud run at 15718c3); 81 before the last driving fix. |
| geo_reuse | BUILT | `geo/import_terrain.py`: any source file x any site file, multi-tile mosaics included. |
| corridor_visual | BUILT | 1 m ground of the corridor and Pine Trail from OpenStreetMap (`geo/routes/`), 1,180 m, no step between patches (G_corridor_visual). Drawn in the live view, scenario lab, small map and "Trail drive" page. |
| imagery | BLOCKED | No imagery host reachable from the cloud; needs a licensed orthophoto on the Mac. |
| scenario_lab | BUILT | Versioned, seeded scene priors: terrain error, trees, rocks (movable/anchored), logs, blocked trail, low traction, hotspots, sensor noise. |
| calibration_ready | BUILT | Measurement sheet (`rover/measure.py`), log format (`logs/`), fit of friction, torque and drag with held-out check drives (`calibration/`), metric module and acceptance test. Never run on a real log. |
| api | BUILT | `embr_twin/api/app.py`: FastAPI and WebSocket, versioned messages, provenance on every number, replay, campaigns (acceptance test G_api). |
| god_view | BUILT | Mission control in `embr_autonomy/twin/web` (live, scenario lab, forecast, replay and compare, data), started by `run_demo.sh`. Acceptance tests G_frontend, G_frame_parity. The older Viser viewer still works. It has slope and risk colouring, a small map, a map of risk by place and run downloads (CSV, JSON, zip). The robot camera is shown as unavailable because the rover model has none. Still missing from the V4 screen list: a slippery zone inside a patch. |
| manual_auto | BUILT | Keyboard and stick, dead-man, takeover from autonomy, latched emergency stop (G_manual_override). The stop holds on 20 degree slopes, assuming powered drives. |
| mission_classical | BUILT | Blind search, probe, register and return. More than 10 s against a tree, log or fixed rock is no success since 2026-12-26. 10 of 12 on the gate's own worlds (55 to 95%, limit 70%, cloud run at 15718c3), 35 of 36 hot spots, none false, none twice. Older code and rule: 23 of 24 (`docs/missions/README.md`), of which 13 had touched something. |
| duplicate | BUILT | `mission/targets.py`; repeats rejected by distance, checked against the hidden spots in `eval/mission.py`. |
| demo_release | PARTIAL | `run_demo.sh` starts it from a clean checkout and `--smoke` checks it. No release tag. |
| ppo_flat | BUILT (evidence) | Three trainings from nothing, 150,000 steps each (`policies/ppo_flat_seed0` to `2`): each reaches 20 of 20 goals on flat ground, from sensors alone (G_ppo_flat, cloud run). Not for real ground. |
| ppo_curriculum | PARTIAL | Practice covers 11 scenarios of `rover_readiness_v1` and repeats failed worlds; scored per scenario by `rl/exam.py`. Needs the long run. |
| sac | BUILT (evidence) | Three trainings, 100,000 steps each, same task as PPO: each 20 of 20 on flat ground (G_sac, cloud run). |
| hybrid | BUILT (untrained) | `rl/hybrid.py` `HybridDriver`: learned driver with planner takeover near obstacles, at the goal and after a stall; needs a trained policy. |
| corridor_drive | BUILT, needs helps | `eval/corridor.py` drives all 1.2 km as one trip and counts helps; G_corridor_drive checks that nothing jumps or is drawn anew. The dashboard plays trips back. |
| mission_learned | NOT BUILT | Depends on mission_classical + trained policy. |
| full_release | NOT BUILT | Depends on all above. |

## Rover PR recovery (EMBR_EXISTING_ROVER_PR_RECOVERY.md)
| Gate | Status | Notes |
|---|---|---|
| R0 Source recovery | PARTIAL | Cloud: pinned SHAs, PR tests (V5 evidence). Cursor checkout + ancestry diff = MAC (harness agent task). |
| R1 Rover baseline | BUILT (evidence) | 141 upstream tests pass in CI; forward/reverse/turn/brake traces from `checks/rover_traces.py`. Gate needs `harness verify`. |
| R2 Three-room thermal | BUILT (evidence) | Code of PR 88 (`96b38fe`), read from a checkout: all three rooms end at the hot spot, probe 73.7, 74.0 and 74.2 C, decisions from sensors only. The rooms have no chance in them: seeds 1 to 5 give the same run, so this is one run per room and no rate. Room 3 is told where the spot is. The gate's input path exists only in the rover repository (`state/proposals/R2_three_room_thermal.md`). |
| R3 Teammate changes | TEAM | Technical review and `reconciliation.json` can be written in the cloud; which pull requests merge is the team's decision. Tests ran clean for 90/92. |
| R4 Reusable model | BUILT (evidence) | The same bodies, motors, masses and sensor places in an upstream room and on the hill (G_robot_reusable). |
| R5 Outdoor physics | BUILT (evidence) | Real metric terrain, settlement, climb/descent/cross-slope, collision, traction; reset-only pose writes (test). |
| R6 Outdoor thermal | BUILT, never fed a real frame | Hot spots through the upstream thermal sensor, labelled synthetic. `sensors/thermal_frames.py` puts recorded or live Lepton 3.1R frames in its place; tested on synthetic frames in the camera's format. |
| R7 God View parity | BUILT | The dashboard draws MuJoCo poses on the physics terrain and replays recorded runs exactly (G_frame_parity, G_replay_compare). |
| Deliverables (knowledge/embr/*.md) | BUILT | All six files exist; TWIN_PIPELINE.md added. |

## Original chat goals (Aryan's briefs B1 "Harness V5" and B2 "God Agent", 2026-12-04)
B1 section 2 lists what the finished platform must let Aryan do. Status of each:
| Goal (B1 s.2) | Status | Where / what is missing |
|---|---|---|
| Reconstruct real terrain | BUILT | 1 m bare-earth lidar DTM and Copernicus 30 m DSM at Quail Ridge (`embr_twin/geo`). |
| Import other mountains/regions via a reusable pipeline | BUILT | `geo/import_terrain.py` (`--source`, `--bbox`, `--crs`, `--name`; or `--file` for any GeoTIFF), multi-tile mosaics included. |
| Simulate the actual EMBR rover in MuJoCo | BUILT | Upstream CAD rover; mass, COM, inertia and torque estimated as ranges from the CAD parts (`rover/budget.py`, about 50 kg). Not weighed. |
| Manually drive uphill, downhill, uneven terrain | BUILT | Manual mode + e-stop in the viewer and API; slope traces in `checks/rover_traces.py`. |
| Run classical and learned controllers | PARTIAL | Classical runs; learned drivers exist for flat ground only, and the dashboard keeps them off until their gate is signed. |
| Obstacles and environmental uncertainty | BUILT | Scene priors: terrain error, trees, rocks, logs, blocked trail, friction, sensor noise, motor torque, mass. |
| Hundreds of randomised simulations | BUILT | `python -m embr_twin.montecarlo --episodes 500 --workers 8`; per scenario and with rover unknowns: `python -m embr_twin.forecast run` (resumable). |
| Conditional probabilities of success, collision, stuck, unsafe tilt, mission completion | BUILT | Drives: `docs/forecasts/`, eight scenarios with ranges, winter and three routes besides. Whole missions: four scenarios, 30 each (`quail_ridge_missions_v1`, older code). |
| Compare alternative routes and controllers | BUILT | Controllers: paired McNemar compare. Routes: two other mapped ways to Quail Ridge (`geo/alternatives.py`) and paired forecast legs on each (`forecast/routes.py`), shown on the Forecast page. |
| Polished interactive 3D God's-eye dashboard | BUILT | `./run_demo.sh`; live, scenario lab, forecast, replay and compare, trail drive, data. |
| Later calibrate against the physical rover | PARTIAL | `python -m embr_twin rover template / build`; needs the rover. Fitting to logs is built (`calibration/fit.py`); sheets, drives and logs for the first days: `python -m embr_twin field`. |
| Engineering platform, not a game | BUILT | Every number traces to a source, a run or an ASSUMED label; probabilities are labelled conditional. |

Other explicit asks in B1/B2:
| Ask | Status |
|---|---|
| Audit every V4 file (B1 s.3), deep research with real sources (s.4-5), agent team with configs (s.6, B2 s.5), bounded loop with signed evidence (s.7, B2 s.11-12), requirements files (B2 s.2), routing index (B2 s.13), roadmaps, review, V5 zip (s.21-22) | DELIVERED 2026-12-04 (H1-H16 in REQUIREMENTS_TRACEABILITY.md); kit tests 45 pass in CI. |
| Investigate the existing rover and PRs 13/84/88/90/92 (B1 s.8, B2 s.9) | DONE read-only in the cloud: sim is on main (PR 60), 141 tests pass. Cursor comparison = MAC. |
| Manufacturing parameter registry with provenance (B1 s.9) | SEEDED (`spec/parameter_registry.seed.json`); real CAD/BOM not available. |
| Monte Carlo variations (B1 s.14): terrain error, friction, obstacles, rocks, logs, motor strength, mass, sensor noise | BUILT. COM shift and battery: BUILT as estimated ranges (`rover/budget.py`, `rover/endurance.py`). Late commands: BUILT (`command_delay_s`, world `quail_ridge_readiness_v1`). Snow and battery drain while driving: BUILT, ASSUMED values (`scene/snow.py`, `rover/battery.py`, study `quail_ridge_winter_v1`). Soil type beyond friction: NOT BUILT. |
| Sensor dropout and latency (B1 s.12) | Lidar dropout, stale scans and GNSS outage stop or degrade the rover (tested). Late lidar, IMU and GPS readings: BUILT (`sensors/latency.py`, scenario `late_sensors`); a scan older than 0.25 s is unknown space and stops the rover. |
| Sensitivity analysis and risk heatmaps (B1 s.14) | BUILT: `forecast/analysis.py` ranks what moves the odds, corrected for looking at many factors; risk by place in 80 m squares on the dashboard, no number under 5 drives. |
| Sim-to-real calibration workflow (B1 s.15) | BUILT on simulated logs (`calibration/`); needs the robot. |
| Backend API, no frontend coupled to stepping (B1 s.17) | BUILT (FastAPI and WebSocket) |
| Earlier conversation transcript (B2 s.1) | NOT UPLOADED: requirements known only where V4/RD restate them. |

## V5 requirements
P1, P3, P5, P8, P9, P12, P13 (seed), P14 (paired compare) BUILT; P2, P4, P6 (needs trained RL), P7, P10, P11, P15 PARTIAL as above. H1-H16 as in REQUIREMENTS_TRACEABILITY.md (unchanged, DELIVERED).

## What cannot be finished from the cloud, and why
1. ~~Make the repo public~~ done by Aryan (2026-12-10).
2. **Orthophoto:** City GIS hosts are blocked here. (1 m lidar terrain: done 2026-12-22. Route: done 2026-12-24 from OpenStreetMap through Overture Maps.)
3. **Teammate PR decisions (R3):** the team decides which PRs merge. (GitHub is the source, so the Cursor copy is no longer needed; the three-room run works in the cloud.)
4. **Real mass, COM, drive topology, friction, sensor noise:** need the physical rover (weigh it, drag test, IMU log).
5. **Signed gate verification:** needs Claude Code signed in, on the Mac. The long training run is not blocked by a machine; it waits for an idea that beats the planner (ROADMAP B4).
6. **macOS:** the build pack reports PR 2 running on Thanmay's Mac (LOCAL-RUN, 2026-12-26). The runs behind this file are cloud runs on Linux; signing and the proof training on the Mac are still to do.
