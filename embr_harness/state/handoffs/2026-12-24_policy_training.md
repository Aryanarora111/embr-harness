# Handoff: training the driving policy

Everything needed to train is in the repo and tested. **The long run has not been done**, and there is no
released policy yet. Nothing here is VERIFIED; every number is a simulation result.

## Start here
Setup: `HANDOFF.md` section 2. Then, from the repo root with the venv active:
```bash
python -m embr_twin.rl.pipeline --recipe proof          # first: does the chain work on this machine? (its policies are bad, that is fine)
python -m embr_twin.rl.pipeline --recipe taught         # then: is the taught starting policy good? measured 80 minutes on 4 cores
caffeinate -i python -m embr_twin.rl.pipeline --recipe quail_ridge     # the long run (drop caffeinate on Linux)
```
Stop it whenever you like; the same command continues. **Run it from its own checkout**
(`git worktree add ../train-tree`), because exams refuse to mix results from different code versions.
Look at `runs/pipeline/quail_ridge/leaderboard.md`.

**Before the long run:** the policy first copies the classical planner. If the planner's steep-slope turning has been
changed since your last teaching round, delete `runs/pipeline/<name>/` and start fresh.

## What the pipeline does
| Stage | What | Where |
|---|---|---|
| teach | imitate the planner (DAgger) | `rl/imitate.py` |
| practise | PPO from the best policy, several seeds as parallel processes, failed worlds repeated | `rl/train.py`, `rl/practice.py` |
| examine | same unseen rovers and places for every candidate and the planner | `rl/exam.py` |
| keep | a candidate replaces the best only if it does better | `rl/pipeline.py` |

- Settings: `rl/recipes/*.json`. Rovers, worlds, places: `forecast/studies/rover_readiness_v1.json`. Targets:
  `rl/targets/rover_readiness_v1.json` (proposed values, for the team to change). Another site or data set is another study file.
- Practice covers what the real rover might be: a new ~50 kg body each episode, 30% lighter, 40% heavier, extra payload, weak
  motors, slippery, steep, deadfall, poor GPS, bad gyro, late commands. The ranges are ASSUMED.
- The policy sees sensors only, plus a short memory (`rl/memory.py`) of how the rover answered its last requests, so it can adapt.

## Where it stands (MEASURED, commit 8fa36fd, development worlds 9,500,000+)
Same 88 unseen drives for both (11 scenarios, 8 each):

| Driver | Reached the goal | Against the planner |
|---|---|---|
| Classical planner | 52 of 88 (59%) | |
| Taught policy (4 rounds, 622 drives, no PPO) | 30 of 88 (34%) | -25 points (interval -36 to -12) |
| Same policy after 100,000 PPO steps, seed 0 / seed 1 | 16 / 17 of 88 | -41 / -40 points |

**Do not start the long run with plain PPO.** Both seeds got worse, and the pipeline rightly kept the taught policy. The checkpoints move
steadily away from the teacher (forward error 0.24 to 0.35, turn error 0.35 to 0.42 on the last recordings) and the value network forgets
what it learned (explained variance on those recordings 0.98 to about 0.5). One PPO update sees only about 2,000 steps, a handful of drives.

**Tried against that: rehearsing** (`train.py --teacher-data`, 40 imitation batches after every update, `rl/anchor.py`). Same start, seeds and
steps: 23 and 25 of 88. The drift is gone (errors stay at 0.24 and 0.35), so it prevents most of the damage, but 100,000 steps of it did not
improve the policy either.

**What limits the policy now is the number of different drives it was taught on.** Networks fitted from scratch on part of the recordings,
tested on 78 drives they never saw (share of drives, forward and turn error): 66 drives 0.35 / 0.54, 193 drives 0.30 / 0.48, 552 drives
0.26 / 0.45. On their own recordings the error is 0.12 / 0.27, so they memorise, and the curve is still falling. Teach on more worlds first.

The policy drives now, so the fix for copying itself (below) works, but it is clearly worse than the planner. Its failures are mostly
running out of progress (42) and standing still (16). It never tipped over. Weakest: `weak_drive` 0 of 8, `poor_gps` 1 of 8,
`slippery` 1 of 8; eight drives per scenario is too few to rank them.

## How long, and what to expect
MEASURED: about 35-45 simulated steps per second per core on the cloud machine (2.1 GHz Xeon, 4 cores). ESTIMATE from that: one cycle
of the long recipe is 3 million steps, about 5 to 6 hours on 4 such cores. An M2 has not been timed; `proof` tells you.

| Sign | Meaning |
|---|---|
| teaching log `reached_goal` 66% in round 0, then 55%, 44%, 47% | normal (measured on commit 8fa36fd). Round 0 is the planner alone; later rounds hand the wheel to the policy more and more |
| PPO log `rollout/success_rate` below the exam score | normal, half the practice is on worlds that failed before |
| `explained_variance` stays above about 0.5 | good; near 0 or negative for long means the value network is lost |
| `rollout/success_rate` falls steadily for 200,000 steps | stop, lower `learning_rate` in the recipe to 3e-5 |
| `sim_error` drives in `exam.json` | a bug, not a bad policy; the row holds the traceback |

## Is it getting better?
Trust the exam, not the training reward. In `leaderboard.md`, "Against the planner" compares both on the same rovers and places;
`exams/<code>/<policy>/exam.md` has the interval and the state of each target. With 330 drives per exam, treat changes of a few
percentage points as noise. `state.json` under `history` lists each cycle's gain and whether it was kept.

## If it stalls (two cycles without a kept candidate)
Change one thing at a time, and log it with `python3 embr_harness/harness.py exp add`. These are suggestions, not tested here:
1. Read the scenario table in `exam.md` and watch failed drives (their scenario and draw are in `episodes.jsonl`). Bugs come first.
2. If one scenario drags, copy the study, keep that scenario and `nominal`, and practise on it for one cycle.
3. Learning rate 3e-5 if scores jump about, 3e-4 if nothing moves.
4. More teaching rounds or episodes if the taught policy is far below the planner before PPO starts.
5. If slopes stay the problem, compare with `hybrid:<policy>`, where the planner takes over after a stall.
6. Reward last (`rl/env.py`, `step`): a new reward makes old and new training curves incomparable; exams stay comparable.

## When a good policy exists
```bash
python -m embr_twin.rl.exam --policy runs/pipeline/quail_ridge/<best> --seed-base 8200000 --draws 40 --out runs/exam/final
python -m embr_twin.rl.learned runs/pipeline/quail_ridge/<best> --name quail_ridge_ppo_v1 --results runs/exam/final/exam.json
```
World range 8,200,000+ is unused: use it **once**, for the claim. The second command copies the policy to `embr_twin/policies/`; then
`policy:quail_ridge_ppo_v1` works in every command, the API and the forecast. Commit that folder. Continue later with
`--start policy:quail_ridge_ppo_v1`.

## When the real rover exists
1. Weigh it, measure torque and drag, and narrow the ranges in `rover/budgets/embr_cad_v1.json` and the prior (each has `estimate_by`).
2. Save its drives in the format of `embr_twin/logs/format.py` (Parquet, 50 rows per second, units inside). `logs/record.py` writes
   simulated drives the same way, so both can be compared directly.
3. Run the pipeline with `--start` from the released policy.

## Tried, so nobody repeats it
- A "does this log come from a rover in our range" check using wheel speed and turn rate on level ground: dropped. It could not tell the 4 kg
  rover from the 50 kg one, because the speed loop hides mass, and it rejected our own mid-range rover. It needs motor current in the log, or
  a slope or coast-down test.
- **Copying itself.** The first proof run reached 0 of 22 goals although its error on recordings was tiny (0.03): the network repeated its own
  last request instead of looking at the ground. Shuffling those four inputs raised the error to 0.5, which proves it. They are now hidden while
  imitating (`rl/imitate.py`, `fit`); PPO gets them. With that, the taught policy reached 30 of 88 (rover and exam size also changed in between). A very low `action_error` is a warning, not a success: judge by the exam.
- Imitation of the 2026-12-24 planner (first observation version): 59 of 80 on development worlds 3,000,000+. No planner score on the same
  80 worlds exists, so this is not a comparison.
- Skipping thermal readings and rewriting the control tick made simulation about 30% faster with equal states. The rest is MuJoCo itself
  (20 steps of 1 ms per control tick).
- macOS on GitHub: no machine was ever assigned for `macos-latest`, `macos-15`, `macos-26` or `macos-15-intel`. Run the tests on the Mac.

## World seeds
| Range | Use |
|---|---|
| 3,000,000+ | development, single setup |
| 8,200,000+ | one final claim, unused |
| 9,100,000+ | forecast |
| 9,500,000+ | development exams |
| 100,000,000+ / 200,000,000+ | teaching / practice |
