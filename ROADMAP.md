# Roadmap: what is left, in order

Work from the top. Every row is safe to stop and continue with the same command unless it says otherwise. Durations were
measured or estimated on 4 cloud cores (2.1 GHz); a Mac mini M2 has not been timed. "Good result" is a sign to go on, not a gate.
Status of each original goal: [GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md). Setup: [HANDOFF.md](HANDOFF.md).

## A. Needs thinking (code)
| # | Step | How to start | Good result |
|---|---|---|---|
| A1 | Turning on steep slopes. Most failed drives lose ground while pivoting on 10-25 degrees, back off and run out of time. Facing straight up or down, the simulated rover turns about 3 degrees in 5 s; across the slope about 73. Turn while across the slope, avoid headings near straight up or down when another turn is coming, do not repeat a pivot the gyro does not see | `embr_twin/autonomy/planner.py`; reproduce with scenarios `steep`, `slippery`, `deadfall`, draw 0, episode 2 | More of the same worlds succeed than before in `forecast compare`, none of the tests worse |
| A2 | Emergency stop on a steep slope: at 20 degrees the rover rolls back about 6 cm/s, because the stop also drops the speed loop. Holds at 10 | `rl/env.py` `coast(hold=False)`, `control/drive_loop.py` | Moves less than 0.1 m in 10 s at 20 degrees, and still latches |
| A3 | Mission on the 50 kg rover: tune on development worlds only | `python -m embr_twin mission --seeds 12 --seed-base 3100000 --out runs/missions/dev` (about 10 min per 3 missions) | At least 10 of 12 on development worlds |
| A4 | Track contact: the simulated rover stands on its four outer wheels, not on the full tracks. It likely understates grip in turns | `embr_harness/knowledge/06_MECHANICAL_AND_PHYSICS.md`; needs a drive log or a pull test to settle | Turn rate in simulation matches a measured one |

## B. Just run it (after A1, because all of these depend on the planner)
| # | Run | Time | Good result |
|---|---|---|---|
| B1 | `python -m embr_twin forecast run --out runs/forecast/qr1_new` then `report`, then `compare` with the committed run ([how](embr_harness/state/handoffs/2026-12-24_forecast.md)) | 90 min | Dry day above 79%, steep and slippery above 56% |
| B2 | `python -m embr_twin forecast run --study quail_ridge_trail_v1 --out runs/forecast/trail_v1` | 90 min | Better than B1: Pine Trail is mostly under 7 degrees |
| B3 | `python -m embr_twin train --recipe proof` | under 1 h | Finishes with a leaderboard; the score does not matter |
| B4 | `python -m embr_twin train --recipe quail_ridge`, in its own git worktree ([signs to watch](embr_harness/state/handoffs/2026-12-24_policy_training.md)) | 10-12 h | The leaderboard's best policy beats the planner on the same worlds |
| B5 | Final exam of that policy on unused worlds 8,200,000+, **once** | 1-2 h | Meets `embr_twin/rl/targets/rover_readiness_v1.json` |
| B6 | Release it (`python -m embr_twin.rl.learned ...`), commit the folder in `embr_twin/policies/` | minutes | `policy:<name>` drives in the dashboard and in every command |
| B7 | Mission claim on unused worlds: `python -m embr_twin mission --seeds 24 --seed-base 7000000 --out runs/missions/claim`, **once**, after A3 | 1-2 h | At least 70% succeed (gate G_mission); report the interval |
| B8 | Whole missions in each scenario: `python -m embr_twin forecast run --task mission --scenarios nominal --draws 20 --episodes 1 --out runs/forecast/missions` | 2 h | Odds of a complete mission, with their range |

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
| 7,000,000+ | mission claim, unused |
| 8,200,000+ | policy claim, unused |
| 9,100,000+, 9,500,000+, 9,800,000+ | forecast, development exams, independent testing |
| 100,000,000+ and 200,000,000+ | teaching, practice |

## Not modelled
Snow, soil types beyond a friction value, sensor delay other than late commands, battery drain during a drive, and a risk map of the area.
