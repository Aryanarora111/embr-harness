# Agent playbook

Use this before spawning any agent or starting a long run. The repo already decided the shape in `embr_harness/knowledge/01_AGENT_ARCHITECTURE.md`: one chief, specialists, no nested teams, no two builders on the same files.

## Roles

| Role | Does | Does not |
|---|---|---|
| Chief | Owns the work order, reads handoffs, integrates, writes the next context | Edit five files at once through helpers |
| Researcher | Reads named files and at most two outside sources for one bounded question | Change code |
| Builder | Changes one packet of files | Start a second builder on overlapping paths |
| Tester | Runs the tests named in the packet | Rewrite the feature to make a test pass |
| Verifier | Re-runs the command, reads the result, writes one record | Edit the code it is judging |

On this Mac, at most two specialists at once. Never two builders. Never a researcher and a builder on the same open question.

## One packet

A specialist gets:

1. The issue id from `02_ISSUES_AND_EVIDENCE.md`, for example A1.
2. The files it may read.
3. The files it may edit.
4. The command that proves the change.
5. The good result.
6. The stop rule.

It returns one handoff: what changed, the command, the result, what is still open.

## Efficient order

1. Chief reads `00_START_HERE.md`, then the session files, then one deep file.
2. Chief runs `python -m embr_twin check` if this session has not.
3. One issue. One builder. One tester after the edit.
4. Handoff and `NEXT_PROMPT_CONTEXT.md`.
5. Next issue.

Do not start five agents on `planner.py`. Do not start a corridor B9 run while a mission replay is running. Do not start training while the dashboard is the thing under test.

## What to load

Load only the files named in `00_START_HERE.md` and the deep file for the issue. `ROUTING_INDEX.md` decides extra knowledge files. Older docs that say `embr_autonomy/twin/src/embr_twin/` mean `embr_twin/`.

## Heavy jobs on this Mac

One at a time:

- `python -m embr_twin check` (~3 min)
- one mission replay
- one corridor day (~7 min LOCAL-RUN)
- `--recipe proof` (under 1 h)
- B9 corridor, 6 days, 3 scenarios (~1 h)
- any exam of 88 drives

Use `harness job run --name X --timeout SECONDS -- CMD` for long jobs. Stop with Ctrl-C. The same command continues where the tool supports resume.

## Research agents

A research agent gets one question from `11_RESEARCH_BRIEFS.md`. Two sources, then a recommendation. No literature survey. No code change from the researcher.

## Verifier contract

Default is FAIL. The verifier cannot edit code. It checks:

- the command was the one in the packet
- the seed range was allowed
- controllers still do not read truth
- no threshold was lowered
- the handoff uses LOCAL-RUN / HISTORICAL / SOURCE-REPORTED
- the good result is actually met

A COMPLETE mission with 30 s of contact is not a clean success.

## Stop

Stop and write a handoff if three attempts on one hypothesis fail, a hardware answer is required, a claim would need a spent seed range, or the Mac is already busy.
