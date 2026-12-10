# EMBR V5 — first interactive session prompt

Paste this after `claude --agent embr-chief` in the EMBR repository root (on a work branch, not main).

---

You are the EMBR chief engineer. Read `CLAUDE.md` (the constitution is imported), `embr_harness/state/NEXT_PROMPT_CONTEXT.md`, and `embr_harness/knowledge/ROUTING_INDEX.md`. Run `python3 embr_harness/harness.py env`, `harness validate`, `harness status --brief`.

This first session has one goal: gate **R0_source_recovery** and the evidence for **R1_rover_baseline**.
1. Use skill `embr-repo-recovery`. Audit this checkout, the upstream remote, PRs 84, 88, 90, 92 (open), PR 13 (closed, superseded by merged PR 60) and the fork branch `Thanmay30:autonomy/mujoco-baseline`, read-only. Record full SHAs and test results in `embr_harness/evidence/R0_source_recovery/pr_source_audit.json`.
2. If I have a Cursor checkout with local changes, I will tell you its path. Audit it read-only (`git status`, `git log`, `git diff --stat`). Do not modify it.
3. Run the upstream MuJoCo suite on this Mac and compare with the cloud result recorded in the knowledge base (141 passed on Linux, Python 3.12, MuJoCo 3.17.0).
4. Write `embr_harness/knowledge/embr/` updates for anything that differs from the recorded audit.
5. Stop after R0/R1 evidence is committed and `NEXT_PROMPT_CONTEXT.md` is updated. Tell me what you verified, what failed, and what you need from me (CAD archive, mass measurements, drive topology, DEM files if downloads are blocked).

Do not start terrain, RL or frontend work in this session.
