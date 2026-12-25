# Handoff: harness checks and the self-fixing loop (2026-12-25)

Branch `claude/project-thread-3okzl4`, based on `35b0f5c`. No gate is VERIFIED.

## Start the loop on a new machine or account
1. Set up as in `HANDOFF.md` section 2, option A, with the venv active, and commit the install: the loop checks commits, not loose files.
2. `export EMBR_PYTHON="$PWD/.venv/bin/python"`
3. Run `claude --agent embr-chief` once: sign in and trust the folder, otherwise the project's allow rules are ignored.
4. `embr_harness/ci_check.sh` must pass. It includes a rehearsal of the loop without Claude (about 2 minutes).
5. Short first run, then longer ones:
   ```bash
   python3 embr_harness/harness.py loop --branch embr/auto-1 --minutes 30 --iterations 1
   ```
   `--model` and `--effort` control how much of your plan it uses. The report is in `embr_harness/state/loop_reports/`.
   Stop it with `touch embr_harness/state/STOP`. Exit codes: `knowledge/02_AUTONOMOUS_LOOP.md`.

## What signing a gate needs
- Its dependencies are VERIFIED, its acceptance tests exist and are frozen, and every input path matches a file.
- Its numbers are measured by `embr_twin/checks/metrics/<gate in lower case>.py` (`measure() -> dict`). Committed numbers do not count.
- A PASS record from `embr-verifier`, whose session differs from the builder's.
- The loop reruns everything on the commit and signs. The key is made per checkout in `~/.embr-harness/keys/`; never copy or commit it.
  On another machine or path, earlier signatures read STALE, so the gates have to be verified again there.

## What fails now, and why
| Gate | State |
|---|---|
| R0 | Checks pass unsigned. Needs a verifier record, then the loop. The Cursor copy was not inspected (Aryan: GitHub is the source) |
| R1 | All checks passed in the loop rehearsal, whose clone froze the tests. Next: R0 signed, `freeze-tests R1_rover_baseline`, verifier |
| R2, R3 | Not started here: thermal acceptance tests, and a decision file for PRs 84, 88, 90, 92 |
| Other gates, on this branch | No metrics generator and no acceptance test yet, so they fail. That is intended |
| Terrain gates | Also fail "no hardcoded area": Quail Ridge is named in `embr_twin/geo/`. Recheck after combining branches |

The loop has not run with a signed-in Claude yet, only with a scripted stand-in.

## With Cursor instead of Claude Code
- Works: all Python commands (`harness.py status`, `check`, `validate`, `freeze-tests`, `task`; `ci_check.sh`; tests; simulator; training). They need no Claude account.
- Does not work: `harness.py loop`, which starts the `claude` command, so it needs Claude Code installed and signed in.
- Not enforced: the sandbox, permission rules, hooks and agents in `.claude/` are written for Claude Code. Ask Cursor to read `CLAUDE.md`,
  `embr_harness/CONSTITUTION.md` and this file, and do not let it edit the protected files or sign gates.

## Prompt to continue
> Read HANDOFF.md, CLAUDE.md and embr_harness/state/handoffs/2026-12-25_harness_loop.md. Run embr_harness/ci_check.sh and
> `python3 embr_harness/harness.py status`. Take the first ready gate, write what it lacks, and run `harness.py check <gate>`.
> Do not edit protected files, lower a threshold or call a gate verified. Commit each finished step and update NEXT_PROMPT_CONTEXT.md.
