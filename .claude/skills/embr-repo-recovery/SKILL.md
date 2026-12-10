---
name: embr-repo-recovery
description: Recover and audit the existing EMBR rover sources (upstream main, PRs 84/88/90/92, closed PR 13, fork branch, the person's Cursor checkout) read-only before any twin work. Use for gates R0–R3.
when_to_use: Starting work on a fresh machine, or when a source SHA or PR state may have changed.
allowed-tools: Read, Bash, Write
---
Read `embr_harness/knowledge/embr/PR_SOURCE_AUDIT.md` first; it records what was verified on 2026-12-04.
1. Never push, comment, approve or merge. Fetch PR heads into a private namespace: `git fetch origin pull/<n>/head:refs/embr-audit/pr-<n>`.
2. Record full 40-character SHAs, state (open/closed/merged where knowable), changed paths, and test results per source in `embr_harness/evidence/R0_source_recovery/pr_source_audit.json` (schema in the knowledge doc). Set `local_checkout` to the person's Cursor checkout path and its `git status --porcelain` summary; if absent, write `null` and say so.
3. Run the upstream suite: `cd embr_autonomy/simulation/mujoco && PYTHONPATH=$PWD/src python -m pytest -q` (the PYTHONPATH avoids subprocess tests importing an installed copy). Save the log under the evidence folder.
4. Inspect each PR in a separate worktree. Do not merge PRs into the work branch without the person's approval; reconcile by reading.
5. Note PR #88's `test_heat_track::test_the_histogram_finds_the_hidden_spot` failed on Linux at 69.891 vs 70.0: treat as platform-sensitive until re-run on the Mac.
