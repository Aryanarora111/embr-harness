# Roadmap: what is left, in order

Work from the top. Every row is safe to stop and continue with the same command unless it says otherwise. Durations were
measured or estimated on 4 cloud cores (2.1 GHz); a Mac mini M2 has not been timed. "Good result" is a sign to go on, not a gate.
Status of each original goal: [GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md). Setup: [HANDOFF.md](HANDOFF.md).

## A. Needs thinking (code)
| # | Step | How to start | Good result |
|---|---|---|---|
| ~~A1~~ | Done 2026-12-25: turning on steep slopes. The pods of a side now turn separately (`control/pods.py`), if the rover allows it (`independent_pods` in the rover budget). Same 72 drives: 50 succeeded before, 58 after | Left: ask the electrical team whether the four motors take separate speeds | |
| ~~A2~~ | Done 2026-12-25: the emergency stop holds, 2 cm in 10 s on 20 degrees (was 60 cm). Assumes the stop keeps the drives powered | Left: ask whether the real stop cuts motor power; then the rover needs a brake | |
| A2b | Wet ground: with friction 0.2 to 0.35 the rover slides off slopes of the same steepness, whatever it does. The planner should refuse such places instead of trying | `autonomy/planner.py`: slope limit from the friction it experiences; scenario `slippery` | Fewer `left_patch` and `no_progress` ends |
| ~~A3~~ | Done 2026-12-25: mission on the 50 kg rover, 11 of 12 development worlds, all 36 hot spots found, none registered twice (`--seed-base 3100000`) | Left: the one failure (3100009) ran out of time on the way home, see A3b | |
| A2d | Two of the 8 exam places fail in almost every scenario. **Place 6:** the rover is set down with its base plate on a bump of about 5 cm and all wheels nearly unloaded; it never leaves. The start check calls this settled. Decide whether such a start is void (a person would set the rover down 30 cm further on) and use the rule for every controller and forecast. In 16 other drives the plate never carried the rover, so it is rare. **Place 3:** GPS error 1.9 m, friction 0.44 and a bank of 20 to 25 degrees; the rover gets close, slides back and tries again | `sim/reset.py`, `forecast/tasks.py`; `python -m embr_twin.rl.exam --policy planner --draws 8` | The rule is written down before new scores are made; old and new scores are never mixed |
| A3b | Going home takes too long in some worlds. The rover can now detour round an obstacle it is caught at (`autonomy/planner.py`); on 72 paired drives that changes nothing (57 against 58), and the 12 development worlds stay at 11: 3100009 now comes home but misses a hot spot. Still open: ground where the wheels turn without moving it, 7000000 with the 50 kg rover and 3100002 without heat with the light `maxon_limited_2nm` | `mission/executive.py` `_return`, `_home_check` | Both come home, and the 12 development worlds stay at 11 or better |
| A2c | Coming home with poor GPS (3 to 6 m error): 24 of 30 missions find the hot spots but cannot confirm they are home. Do not loosen what counts as home in `eval/mission.py`; give the rover something better to find it by, such as a marker at the start that the lidar or camera sees. The team has to agree to the marker (Q19) | `mission/executive.py` `_home_check`; scenario `poor_gps` with `--task mission` | Well above 5 of 30 on development worlds, the other scenarios unchanged |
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
| B4b | Check the shuttle turn (rolls forward and back where weak motors cannot turn the rover in place) on the current planner, then switch it on: `python -m embr_twin.rl.tune --out runs/tune/shuttle --check 150 --check-seeds 221000000 --settings docs/tuning/2026-12-26_shuttle.json`. First result: 118 of 150 against 114, four won, none lost, and no change on the 88 exam drives. Tuning the planner's other settings did not help ([details](embr_harness/state/handoffs/2026-12-26_speed_and_tuning.md)) | 25 min | More won than lost, none tipped |
| ~~B7~~ | Done 2026-12-25: 23 of 24 missions on unseen worlds succeed (95% interval 80-99%), 69 of 72 hot spots found, none registered twice: `docs/missions/README.md`. Gate G_mission asks for 70%; it is not signed | | |
| ~~B8~~ | Done 2026-12-25: 120 whole missions, succeeded: dry 27 of 30, wet 26, 10 kg payload 26, poor GPS 5: `docs/forecasts/quail_ridge_missions_v1/report.md` | | |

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
| Record a drive in the format of `embr_twin/logs/format.py`, compare with a simulated one of the same requests | rover, a level field, a slope | calibration |
| Drag test on the trail; receiver standing still under the trees | rover, receiver | friction and GNSS ranges |
| **Wheel torque at the set current limit.** Below about 1.25 times (friction + 0.16) x weight x wheel radius / 4 the simulated rover often cannot turn (14.5 N m per wheel at 50 kg on grippy ground) | motors, current limit, a scale | the largest cause of failed drives |
| Drive topology, motor current limit, sensors and where they sit, which pull requests merge | the team | [open questions](embr_harness/requirements/UNRESOLVED_QUESTIONS.md) |
| Walk Pine Trail with a GPS; count rocks and logs | one walk | route and scenario ranges |

## E. Sign the gates (Mac with Claude Code signed in)
Follow `embr_harness/state/handoffs/2026-12-25_harness_loop.md`. Most gates still need a measurement module
(`embr_twin/checks/metrics/<gate>.py`) or acceptance tests before they can pass.

## World seeds already used
| Range | Use |
|---|---|
| 1M, 2M, 5M, 6M | spent |
| 3,000,000+ and 3,100,000+ | development: drives, missions |
| 7,000,000 to 7,000,023 | mission claim, spent 2026-12-25 |
| 8,200,000+ | policy claim, unused |
| 9,100,000+, 9,500,000+, 9,800,000+ | forecast, development exams, independent testing (9,810,000 to 9,810,011 and 9,820,000 to 9,820,059 used 2026-12-26) |
| 100,000,000+ and 200,000,000+ | teaching, practice |
| 210,000,000 to 210,239,999 and 220,000,000 to 220,149,999 | planner tuning: search and check, spent 2026-12-26 |

## Not modelled
Snow, soil types beyond a friction value, sensor delay other than late commands, battery drain during a drive, and a risk map of the area.
