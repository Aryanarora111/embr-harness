# Training guide

## What to look at

| File | Why |
|---|---|
| `embr_twin/rl/pipeline.py` | teach, practise, exam, keep |
| `embr_twin/rl/train.py` | PPO and SAC |
| `embr_twin/rl/imitate.py` | DAgger from the planner |
| `embr_twin/rl/exam.py` | Same worlds for every candidate and the planner |
| `embr_twin/rl/hybrid.py` | Planner takeover near obstacles |
| `embr_twin/rl/recipes/proof.json` | Under an hour. Chain check only |
| `embr_twin/rl/recipes/taught.json` | Taught starting policy |
| `embr_twin/rl/recipes/correct.json` | Network that corrects the planner |
| `embr_twin/rl/recipes/quail_ridge.json` | Long run. Do not start |
| `embr_twin/forecast/studies/rover_readiness_v1.json` | Rovers, worlds, places |
| `embr_twin/rl/targets/rover_readiness_v1.json` | Proposed targets |
| `embr_harness/state/handoffs/2026-12-24_policy_training.md` | Why practice failed |
| `embr_harness/state/handoffs/2026-12-26_speed_and_tuning.md` | Why drives fail |
| `ROADMAP.md` B3 to B6 | Commands and stop rules |

## Current facts

- Pipeline stages: teach, practise, examine, keep. A candidate replaces the best only if the exam is better.
- LOCAL-RUN smoke PPO and SAC: policy 0/2, planner 1/2. The chain runs. Those policies are not drivers.
- HISTORICAL: taught policy 30 of 88. After 100,000 PPO steps, 16 and 17. Planner on that older exam, 52. After the belly-reset rule, planner 62 of 88. Scores from before that rule are not comparable.
- Correction network: 49 and 50 against planner 53 on the older exam.
- No released policy in `embr_twin/policies/`.
- Dashboard keeps PPO, SAC, and Hybrid off until their gates are verified.
- Exam is 8 places by 11 scenarios. Places 3 and 6 are the planner's weak places. `weak_drive` is 0 of 8.

## Commands

Chain check on this Mac, once:

```bash
python -m embr_twin train --recipe proof
```

`proof.json` is 1 teach round, 40 episodes, 16,384 PPO steps, 2 exam draws. The score does not matter. The leaderboard must finish.

Planner diagnosis before any new trial:

```bash
python -m embr_twin drives --episodes 1 --workers 1 --policy planner --seed-base <draw-3-or-6-seed>
```

Confirm the exam seed mapping in `rl/exam.py` and `rover_readiness_v1.json` before running. Watch the drive. Write whether the loss is slope, time, contact, or weak turn.

Long run, only after a short trial beats the planner on the same worlds:

```bash
git worktree add ../train-tree
# then, inside that worktree, and only then:
# caffeinate -i python -m embr_twin train --recipe quail_ridge
```

Do not start `quail_ridge` in this software pass unless that trial has already beaten the planner.

## Rules

- Trust the exam, not the training reward.
- One heavy job at a time on this Mac.
- Run a long train from its own worktree. Exams refuse mixed code versions.
- If the planner changed since the last teaching round, delete `runs/pipeline/<name>/` and start fresh.
- Policy claim seeds are 8,200,000 and up, unused. Use them once, after a policy exists.
- Change one thing: planner, reward, practice mix, or ranges. Log it in `embr_harness/state/experiments.jsonl`.
- Reward last. A new reward makes old and new training curves incomparable.

## What to try, in order

From the training handoff, suggestions that were not all tested:

1. Watch planner draws 3 and 6. Every learned driver inherits those losses.
2. Keep `correct` and practise only where the planner fails, with no correction while the planner is doing well.
3. Use more exam places (`exam_draws` 30) before believing a difference of a few drives.
4. Hybrid, where the planner takes over after a stall, if slopes stay the problem.

## Stop signs

- `rollout/success_rate` falls steadily for 200,000 steps: stop, lower learning rate to 3e-5.
- `sim_error` in `exam.json`: a bug, not a bad policy.
- Two cycles with no kept candidate: change one thing, or stop and write a handoff.
- Practice still makes the policy worse: do not start the long run.

## What good looks like

- `--recipe proof` finishes on this Mac and writes a leaderboard.
- Draws 3 and 6 have a written cause.
- A short trial beats the planner on the same worlds before any long run.
- No policy is released until that exam is done on unused worlds.
