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

# Retest of commit 450c7fb, same day

Fresh clone, no code changed by the tester.

- Tests: 266 twin tests, 55 acceptance tests (with a real browser) and 80 harness checks pass; 4 skipped.
- Fixed: the stuck flag (2 of 45 missions instead of all), `checks.turning`, the slick ramp, the 200 kg part. The modules for G_api, G_frame_parity
  and G_replay_compare meet their thresholds; the other two were only covered by the acceptance tests. Contact is reported beside success.
- Open, as the handoff says: the rover wedged at a log end (seed 9810011). Not rerun here.

**Position errors**, draws 50 to 64 of `quail_ridge_gps_v1`, one mission each, now spent:

| Scenario | 1ee3585 | 450c7fb | Together with draws 30 to 44, old and new |
|---|---|---|---|
| Poor GPS | 7 of 15 | 12 of 15 | 11 and 21 of 30 |
| Poor GPS, errors last minutes | not run | 7 of 15 | new: 12 of 30 |
| Normal GPS | not run | 15 of 15 | new: 27 of 30 |

On the same 15 worlds six became successes and one was lost, so the gain with poor GPS holds up. All 45 missions together found 133 of 135 hot spots.

**New defect: one false claim of home.** `poor_drifting_gps`, draw 54 (seed 9,154,000), ends in COMPLETE 1.51 m from home, reporting sigma 0.36 m; the limit is
1 m. The judge counts it as a failure. "Home claimed more than 1 m from home: 0" is therefore 1 in 45 here. The log shows sigma falling from 0.54 to 0.36 m
while the rover goes over the same ground again and again in HOME_CHECK and RETURN. A likely cause, not proven: repeated passes over the
same ground are counted as new evidence. The three reported hot spots are also 0.9 to 1.4 m off.

**Calibration** with values the author did not choose: friction 0.62, torque 11, drag 1.6 and 0.38, 18, 3.0 come back within 3% and 1%. When the rover is really 15% heavier
than its preset, torque and drag come out 10% low and the result still says `trust: yes` (the stated uncertainty of 15% for torque covers it). Weigh the rover first.

# Second test, evening: pull request 2 at d49b5f6

**CLOUD-RUN** (Linux, 4 cores, Python 3.12, MuJoCo 3.17.0). New download, new installation exactly as HANDOFF.md says. The tester wrote the gate tests and
their measurements this time (`2026-12-26_gate_tests.md`), so those are not independent of the tester; the code they examine is by others.

| Check | Result |
|---|---|
| `python -m embr_twin check` | 7 of 7 parts, 64 s |
| `./run_demo.sh --smoke` | passed |
| All tests in `embr_twin/tests` | all pass, 1 skipped |
| All gate tests, with a real browser | all pass; those of learned drivers and the aerial photo are skipped, because there is nothing to test |
| Harness checks | 80 passed, 1 skipped |
| Seed 9810011, the rover on a log | FAULT, "stuck in one place for 300 s; needs a person", 3 of 3 spots found, longest contact 139 s. An honest failure; before, 492 s of leaning passed as a success |
| Pine Trail, one dry day as one trip (day 0) | 5 helps in 1.18 km, 1.5 h: at 11.5, 796, 1048.5, 1050 and 1063.5 m, all "no progress". More than the 3 of the older drive in pieces, where every piece got new rocks and logs |

Found on the way, all fixed:
- `tests/test_corridor.py` failed from a fresh download: a help shifted the rhythm of the track.
- The summary of the winter study showed a number without a source on the dashboard.
- Neighbouring patches of the trail differed by up to 0.053 m at their edges; they now fit exactly.
- The five seeds of the three-room run are one run. Earlier reports counted them as five.

# Third pass: pull request 2 at 15718c3, after the last driving change

The same installation, new code. CLOUD-RUN.

- All twin tests, all gate tests and all browser tests pass; skipped are only the tests of what does not exist (driver for real ground, aerial photo) and one render test.
- On the gates' own worlds: single drives 86 of 100 (81 before, on the same worlds 7 won and 2 lost), search missions 10 of 12 (9 before). Both
  differences could be luck. What counts is that nothing got worse and both limits are met.
- Flat ground: six learned drivers (PPO and SAC, three trainings each) reach 20 of 20 goals each on exam worlds kept from training.
- Of 27 gates with a measurement 23 meet every limit. Not yet: G_rl_curriculum and G_hybrid (no driver for real ground), G_imagery (no photo), G_frontend (19 frames per second
  with software rendering, limit 30; needs a computer with a graphics chip, such as the Mac).
- Measured again on 15718c3: the gates that depend on driving. The others are from d49b5f6; the code they measure did not change. G_frontend's frame rate is from 24 December.

**Not tested:** macOS (the pack's own numbers come from Thanmay's Mac), a long training run, held-out worlds 8,200,000+, anything on the real rover.
