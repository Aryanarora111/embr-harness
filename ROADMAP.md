# Roadmap: what is left, in order

Work from the top. Every row is safe to stop and continue with the same command unless it says otherwise. Durations were
measured or estimated on 4 cloud cores (2.1 GHz); a Mac mini M2 has not been timed. "Good result" is a sign to go on, not a gate.
Status of each original goal: [GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md). Setup: [HANDOFF.md](HANDOFF.md).

## A. Needs thinking (code)
| # | Step | How to start | Good result |
|---|---|---|---|
| ~~A1~~ | Done 2026-12-25: turning on steep slopes. The pods of a side now turn separately (`control/pods.py`), if the rover allows it (`independent_pods` in the rover budget). Same 72 drives: 50 succeeded before, 58 after | Left: ask the electrical team whether the four motors take separate speeds | |
| ~~A2~~ | Done 2026-12-25: the emergency stop holds, 2 cm in 10 s on 20 degrees (was 60 cm). Assumes the stop keeps the drives powered | Left: ask whether the real stop cuts motor power; then the rover needs a brake | |
| ~~A2b~~ | Done 2026-12-26: the planner avoids slopes near the grip it experiences (`PlannerSettings.grip`). It changed little: 62 of 88 against 61 | | |
| ~~A3~~ | Done 2026-12-25: mission on the 50 kg rover, 11 of 12 development worlds, all 36 hot spots found, none registered twice (`--seed-base 3100000`) | Left: the one failure (3100009) ran out of time on the way home, see A3b | |
| A2d | Exam place 3 **can** be done in time, which corrects the earlier note here: a follower that knows the way needs 72 s and 19 m, the planner 206 s because it tries the same bank again and again. Place 6 is solved, 9 of 11 ([why, drive by drive](embr_harness/state/handoffs/2026-12-26_winter_field_and_proof.md)) | `python -m embr_twin.checks.known_route --draw 3 --planner --limit 600`; idea: one slip raises the cost of the whole bank, not only the cells ahead | Place 3 arrives within 150 s in most scenarios, and no loss on 150 fresh worlds |
| A3b | Going home takes too long in some worlds. The rover can now detour round an obstacle it is caught at (`autonomy/planner.py`); on 72 paired drives that changes nothing (57 against 58), and the 12 development worlds stay at 11: 3100009 now comes home but misses a hot spot. Still open: ground where the wheels turn without moving it, 7000000 with the 50 kg rover and 3100002 without heat with the light `maxon_limited_2nm`. Draws 34 and 37 are motors too weak to turn in place (Q13); a rover stuck for 300 s now ends in FAULT. Next idea: plan turns in place away from trunks, a turning rover slides into them ([why](embr_harness/state/handoffs/2026-12-26_trail_and_wedge.md)) | `mission/executive.py` `_return`, `_home_check` | Both come home, and the 12 development worlds stay at 11 or better |
| A2c | Coming home with poor GPS: 13 of 15 unseen missions, and 8 of 20 and then 2 of 20 on two sets of worlds when the GPS stays wrong for minutes, where the rover is often home but cannot prove it ([handoff](embr_harness/state/handoffs/2026-12-26_driver_and_mission.md)). Most failures left run out of time on the way home (A3b, draws 34, 37 and 41 also with normal GPS); the others cannot prove they are home, for which a longer or crossing departure is the idea. Do not loosen what counts as home | `mission/ground.py`, `mission/executive.py` `_return`; study `quail_ridge_gps_v1`, tune on draws 0 to 11, draws 30 to 104 are spent | Above 8 of 20 with lasting errors on draws never used, no false claims |
| A2e | A rover wedged at the end of a low log can stay there for minutes. Four software ways out failed; see Q21 (low sensor, bumper, view to the back). If the team adds one, model it and try again. Until then it ends in FAULT and asks for a person | `sensors/`, `autonomy/planner.py`; seed 9810011 | Longest contact under 10 s |
| A4 | Track contact: the simulated rover stands on its four outer wheels, not on the full tracks. It likely understates grip in turns | `embr_harness/knowledge/06_MECHANICAL_AND_PHYSICS.md`; needs a drive log or a pull test to settle | Turn rate in simulation matches a measured one |

## B. Just run it
| # | Run | Time | Good result |
|---|---|---|---|
| ~~B1~~ | Done 2026-12-25: 960 drives with the slope fix, dry day 80% (73-87), steep 70% (was 55%): `docs/forecasts/quail_ridge_v1_drive_pods/report.md` | | |
| ~~B2~~ | Done 2026-12-25: Pine Trail odds, 600 drives, dry day 83% (77-89): `docs/forecasts/quail_ridge_trail_v1/report.md` | | |
| B3 | `python -m embr_twin train --recipe proof`, once on a new machine. Done in the cloud 2026-12-25, and `--recipe taught` too: starting policy 30 of 88, planner 52 of 88 | under 1 h | Finishes with a leaderboard; the score does not matter |
| B4 | **Wait: practice makes the policy worse.** After 100,000 PPO steps it reached 16 and 17 of 88 goals, before practice 30, the planner 52. Rehearsing the teaching gave 23 and 25, twice the teaching 27, so none of it helped. A network that corrects the planner is built (`--recipe correct`): 49 and 50, the planner on the same code 53. Next ideas, and what to try first ([how and why](embr_harness/state/handoffs/2026-12-24_policy_training.md)). Then `python -m embr_twin train --recipe quail_ridge`, in its own git worktree | trial 2 h, long run 10-12 h | The trial beats the planner; then the leaderboard's best policy beats the planner on the same worlds |
| B5 | Final exam of that policy on unused worlds 8,200,000+, **once** | 1-2 h | Meets `embr_twin/rl/targets/rover_readiness_v1.json` |
| B6 | Release it (`python -m embr_twin.rl.learned ...`), commit the folder in `embr_twin/policies/` | minutes | `policy:<name>` drives in the dashboard and in every command |
| ~~B4b~~ | Done 2026-12-26: shuttle turn (rolls forward and back where weak motors cannot turn the rover in place) on the current planner, 150 new worlds: 121 against 119, three won, one lost. With the first check 7 won and 1 lost of 300. Small and not certain, so it stays off (`shuttle_below` 0); switch it to 0.06 if the real rover turns out to be too weak to turn in place. Tuning the other settings did not help ([details](embr_harness/state/handoffs/2026-12-26_speed_and_tuning.md)) | | |
| ~~B7~~ | Done 2026-12-25: 23 of 24 missions on unseen worlds succeed (95% interval 80-99%), 69 of 72 hot spots found, none registered twice: `docs/missions/README.md`. Gate G_mission asks for 70%; it is not signed | | |
| ~~B8~~ | Done 2026-12-25: 120 whole missions, succeeded: dry 27 of 30, wet 26, 10 kg payload 26, poor GPS 5: `docs/forecasts/quail_ridge_missions_v1/report.md` | | |
| B9 | Pine Trail end to end, all weathers: `python -m embr_twin.eval.corridor --days 6 --scenarios nominal,slippery,poor_gps --out runs/corridor` | about 1 h | Helps per km by scenario; dry is done (`docs/corridor/pine_trail_dry`, 1 to 9 per trip, target under 3), wet and poor GPS are not |

## C. Make it smarter, over and over
1. Look at which scenario of the exam is worst (`leaderboard.md`, then `exam.json`).
2. Find out why with a few drives, and note it in `embr_harness/state/experiments.jsonl` (what was tried, what happened).
3. Change **one** thing: the planner, the reward, the share of that scenario in practice, or the ranges.
4. Train on from the best policy, examine it on the same worlds, keep it only if it is better. The pipeline does this step by itself.
5. When a new range of worlds is needed for a claim, take one that is not in the table below.

## D. Needs the physical rover or the team
| Step | Needs | Closes |
|---|---|---|
| Fill in the measurement sheet, `python -m embr_twin rover build` (HANDOFF.md section 6) | rover, four scales, a luggage scale | robot_model, calibration_ready |
| Drive the 90 s program, then `python -m embr_twin.calibration.fit` (HANDOFF.md section 6) | rover, a level field, a slope to check | calibration |
| Drag test on the trail; receiver standing still under the trees | rover, receiver | friction and GNSS ranges |
| **Wheel torque at the set current limit.** Below about 1.25 times (friction + 0.16) x weight x wheel radius / 4 the simulated rover often cannot turn (14.5 N m per wheel at 50 kg on grippy ground) | motors, current limit, a scale | the largest cause of failed drives |
| Drive topology, motor current limit, sensors and where they sit, which pull requests merge | the team | [open questions](embr_harness/requirements/UNRESOLVED_QUESTIONS.md) |
| Walk Pine Trail with a GPS; count rocks and logs | one walk | route and scenario ranges |

## E. Sign the gates (Mac with Claude Code signed in)
Follow `embr_harness/state/handoffs/2026-12-25_harness_loop.md`. Every gate has its measurement and its acceptance test now
(`embr_harness/state/handoffs/2026-12-26_gate_tests.md` lists what each one gives).

## World seeds already used
| Range | Use |
|---|---|
| 1M, 2M, 5M, 6M | spent |
| 3,000,000+ and 3,100,000+ | development: drives, missions |
| 7,000,000 to 7,000,023 | mission claim, spent 2026-12-25 |
| 8,200,000+ | policy claim, unused |
| 9,100,000+, 9,500,000+, 9,800,000+ | forecast, development exams, independent testing (9,810,000 to 9,810,011 and 9,820,000 to 9,820,059 used 2026-12-26). Study `quail_ridge_gps_v1`: draws 0 to 11 tuned on, 30 to 104 spent. 9,400,000 to 9,439,999: route comparison (`quail_ridge_routes_v1`), spent |
| 9,700,000 to 9,729,000 | forecast `quail_ridge_winter_v1`, draws 0 to 29, spent 2026-12-26 |
| 9,900,000 to 9,999,999 | the gates' own worlds (`embr_twin/checks/`): drives 9,900,000 to 9,900,099, sensors 9,901,000+, missions 9,902,000 to 9,902,011, learned drivers 9,904,000 to 9,904,319. Every version is examined on the same ones, so never train or tune on them |
| 3,050,000 to 3,050,039 | flat-ground drivers, development |
| 100,000,000+ and 200,000,000+ | teaching, practice |
| 210,000,000 to 210,239,999 and 220,000,000 to 220,149,999, 221,000,000 to 221,149,999 | planner tuning: search and checks, spent 2026-12-26 |

## Not modelled
Soil types beyond a friction value, the belly dragging on snow, ruts and ice and the current that only holds the rover still on a slope.

Snow, a battery that runs down and late sensor readings are modelled since 2026-12-26, off by default (`quail_ridge_winter_v1`). What snow does to this rover is ASSUMED.
