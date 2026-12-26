# Independent test, 2026-12-26

Commit `1ee3585` of pull request 2, from a fresh clone set up as HANDOFF.md says (Linux, Python 3.12, MuJoCo 3.17.0). The tester did
not change any code. Simulation only; nothing here describes the physical rover.

## Result
| Check | Result |
|---|---|
| Twin tests | 233 passed, 3 skipped |
| Dashboard and R1 acceptance tests, with a real browser | 50 passed |
| Harness checks / rover simulator tests | 80 passed, 1 skipped / all passed |
| `python -m embr_twin check` | 7 of 7 steps, 56 s |
| `./run_demo.sh --smoke` | passed |
| Search missions, worlds 9,810,000 to 9,810,011 | 12 of 12, all 36 hot spots found, none registered twice |
| Single drives with the planner, worlds 9,820,000 to 9,820,059 | 50 of 60 (95% interval 72 to 91%) |
| Three thermal rooms of PR 88 (`96b38fe`), seeds 1 to 5 | all COMPLETE, probe 73.7 to 74.2 C, no variation between seeds |
| Half the time step (flat, 10 and 15 degrees) | distance changes by 0.02% or less |

## Defects of the test at 727da64 and b314deb, retested
- Fixed: the zero-hot-spot test, `check` with a failed mission, `rover build` with impossible, text or missing input.
- Fixed: the emergency stop creeps 2 cm or less in 10 s up to 25 degrees at friction 0.6 (powered drives assumed). At friction 0.4 on
  25 degrees the rover slides, as friction says it must.
- Fixed: forecast factors are called clear by chance in 60 of 600 studies without effects (10%, as intended; 30 of 200 in a first batch).
- Fixed by reading the code: the manifest covers site, trees and rover simulator; unknown study keys are refused.

## New defects, all fixable in simulation
1. **Mission forecast, "Stalls or slips at some point" means nothing.** 119 of 119 started missions carry the flag, also with no recovery
   at all: in a mission `env.step` compares with the unused goal (0, 0), so every 10 s stop counts, probing included.
2. **Obstacle contact is not in the mission result.** Seed 9810011 succeeds although it leans on `obs_log0` for 492 s without a break from
   t = 484 s, in state SEARCH, mostly standing still: 8 of its 19 minutes. Seed 9810009 is on rocks for 146 s. In the published claim
   (older code) 13 of 23 successes had contact, 6 of them for 10 s or more, the longest 294 s (seed 7000016, 8 s on this commit).
3. `python -m embr_twin.checks.turning` ends in `KeyError: 'torque_needed_nm'`; the row calls it `scrub_torque_nm`.
4. Five gates with working measuring code cannot pass, because `checks/metrics/` has no module for them: G_api, G_frontend,
   G_frame_parity, G_manual_override, G_replay_compare.
5. `checks.rover_traces`, `climb_10deg_low_traction`: the rover slides off the end of the 40 m ramp and tumbles (42 m, tilt 3.09 rad), so
   the numbers of that run mean only "it slid".
6. `rover build` accepts one weighed part of 200 kg when the rover itself was not weighed.

## Goals that can still be closed in simulation, most useful first
1. Not getting pinned on logs and rocks during a search (defect 2), then contact reported beside success.
2. Fitting friction and motor values to a simulated drive log with known answers (`G_calibration_ready`), ready for the first real log.
3. Measurement modules and acceptance tests: 21 of 32 gates lack the test. Start with G_safety, G_classical, G_mission, G_montecarlo,
   G_physics_terrain, G_sensors, whose behaviour is built.
4. Three-room regression test and an adapter for recorded thermal frames (R2, R6).
5. Continuous drive along Pine Trail, comparison of routes, risk map.
6. Dashboard: slope and risk overlay, minimap, robot camera, run download, slippery zone.
7. Late sensor readings.

Not tested: macOS, a long training run, held-out worlds 8,200,000+.
