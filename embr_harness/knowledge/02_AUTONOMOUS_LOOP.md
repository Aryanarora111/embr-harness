# 02 — The bounded autonomous loop

Command (on a work branch; refuses `main`/`master`):
```
caffeinate -i python3 embr_harness/harness.py loop --branch embr/auto-20261205 \
  --minutes 120 --iterations 6 --target demo --model opus --fallback-model sonnet --effort high
```

## Each iteration
1. Acquire `.git/embr-loop.lock` (one loop per repository; `harness recover --clear-stale-lock` if a crash left it).
2. Compute status and ready gates; build the prompt from `prompts/ITERATION.md` + loop facts.
3. Run `claude -p ... --agent embr-chief --permission-mode acceptEdits --max-turns N --output-format stream-json --verbose` with a per-iteration wall-clock cap; on timeout kill the process group.
4. Parse the stream: rate/usage limit → stop with exit 3 (or wait `--wait-on-limit` minutes once); authentication error → stop; no result event → the iteration counts as failed.
5. Hash protected files; any change → revert nothing, stop with exit 4 (TAMPER) and report. The same happens when tests that were already frozen are frozen again; a first freeze is fine.
6. Read and delete `state/nominations.json`; commit the iteration; for ≤ 4 nominated gates run `harness verify` (clean worktree at HEAD, verifier record required), commit signed records, list refused gates with the reason in the report; tag `embr-ckpt/<run>/<i>`.
7. Reap overdue jobs. Progress = new VERIFIED gates, or changed non-state files, or new ledger/experiment entries. Two iterations without progress → stop. Two failed iterations → stop.

## Exit codes
0 target reached · 1 budget exhausted · 2 error · 3 usage limit · 4 tamper · 5 stopped by `embr_harness/state/STOP` file or Ctrl-C.

## Recovery
- Report: `embr_harness/state/loop_reports/<run>.md`. Logs: `embr_harness/runs/` (git-ignored).
- To undo an iteration: `git reset --keep embr-ckpt/<run>/<i-1>` (you, not the agent; agents are denied `reset --hard`).
- Dirty tree at start is refused unless `--resume-dirty`.
- Nothing is pushed. Review the branch, then merge or open a PR yourself.

## What "subscription" means here
A Claude subscription has usage limits that reset on a schedule; it is not unlimited execution. The loop treats a limit as a normal stop, writes the report and leaves the repository consistent. The loop does not pass `--max-budget-usd` (meaningful only with API billing); cap use with `--minutes`, `--iterations` and `--max-turns`.
