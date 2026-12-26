# Claude software build pack — 26 December 2026

This pack is for a new Claude Code or Cursor session that already has the older EMBR markdowns. Read those older files. Then use this pack for the **current software issues**. The physical rover is expected in January. Until then, do the software side.

## Where the code is

| What | Path |
|---|---|
| Twin and harness, PR 2 branch | `~/embr-qualridge-pr2` |
| Branch / commit | `claude/project-thread-tnmvma` at `026212f77758d0da721e18066e567d975556c0bb` |
| PR | https://github.com/Aryanarora111/embr-harness/pull/2 |
| Rover simulator used for the Mac run | `~/embr-qualridge-pr2-autobot` at `b5c751fd` |
| Team year goals | `~/embr/README.md` |
| This pack | `docs/claude_software_build_2026-12-26/` |

PR 2 is still **OPEN**, mergeable, CI green on Ubuntu. It has no reviews. `main` is older. Work on this branch or a local work branch from it.

## Read order

Do not load every markdown in the repo at the start. Use this order.

1. This file. `INDEX.md` lists every pack file.
2. `PROMPT_FOR_CLAUDE.md` — the job.
3. Existing session files, already in the repo:
   - `HANDOFF.md`
   - `CLAUDE.md`
   - `embr_harness/CONSTITUTION.md`
   - `embr_harness/state/NEXT_PROMPT_CONTEXT.md`
   - `ROADMAP.md`
   - `embr_harness/requirements/GOALS_STATUS.md`
4. Then only the pack files for the task in hand:
   - `01_CURRENT_STATE.md`
   - `02_ISSUES_AND_EVIDENCE.md`
   - `03_SOFTWARE_WORK_ORDER.md`
   - one deep file: `04` through `09`
   - `10_AGENT_PLAYBOOK.md` before any agent or long run
   - `11_RESEARCH_BRIEFS.md` before any research
   - `12_ACCEPTANCE_SEEDS_AND_COMMANDS.md` before a claim run
   - `13_JANUARY_PREP_SOFTWARE.md` for the calibration path that waits on hardware
5. Existing handoffs, only when the task needs them:
   - `embr_harness/state/handoffs/2026-12-26_driver_and_mission.md`
   - `embr_harness/state/handoffs/2026-12-26_independent_test.md`
   - `embr_harness/state/handoffs/2026-12-24_policy_training.md`
   - `embr_harness/state/handoffs/2026-12-24_forecast.md`
   - `embr_harness/requirements/UNRESOLVED_QUESTIONS.md`

`embr_harness/knowledge/ROUTING_INDEX.md` still decides which knowledge file to open. Older docs that say `embr_autonomy/twin/src/embr_twin/` mean `embr_twin/`.

## What this pack adds

The older docs already describe the twin, the gates, and the 26 December cloud results. This pack adds:

- A Mac run of PR 2 on 26 December 2026. GitHub had never given this repo a Mac.
- The live search mission, the Pine Trail corridor, two planner drives, and PPO/SAC smoke trains on that Mac.
- The software issues that showed up in those runs, tied to the files that own them.
- A work order that can be done before the rover exists.
- Rules for using agents without wasting the Mac.

## Hard limits

- Simulation only. No robot commands.
- Do not invent mass, torque, friction, GNSS error, battery, or CAD.
- Do not lower a gate threshold, skip a test, or call a gate VERIFIED.
- Do not edit `embr_harness/spec/`, `embr_harness/harnesslib/`, `embr_harness/harness.py`, `.claude/settings.json`, or `.claude/hooks/`.
- Do not push, merge, or comment on the PR unless the person asks.
- Do not start the long training recipe. Practice has made the policy worse.
- Do not loosen the 1 m home rule to raise the success count.
- Odds stay labelled as simulator odds.

## First commands on this Mac

```bash
cd ~/embr-qualridge-pr2
source .venv/bin/activate
export PYTHONPATH="$PWD"
python -m embr_twin check
./run_demo.sh --smoke
```

The venv is already installed in this clone. The rover package is installed editable from the pinned AutoBot checkout.
