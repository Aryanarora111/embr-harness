---
name: embr-evidence
description: How EMBR evidence, gate checks, verifier records and nominations work. Use when deciding whether something is done, or before reporting status.
when_to_use: Reporting progress, claiming a feature works, nominating a gate.
allowed-tools: Read, Bash
---
- Status = `python3 embr_harness/harness.py status`. Nothing else counts (not chat, not handoffs, not JSON you edit).
- `harness check GATE` runs checks in place: quick, unsigned feedback.
- To get VERIFIED: commit → embr-verifier writes `embr_harness/state/verifications/GATE.json` (PASS, commit SHA, own verifier task whose recorded session matches the record and differs from every other task session on the gate, commands_run) → add GATE to `embr_harness/state/nominations.json` → the loop runs `harness verify` in a clean detached worktree and signs with a key you cannot read.
- A VERIFIED gate becomes STALE when its gate definition, input files or frozen tests change. Rework it; do not argue with it.
- Metric files are written by scripts (e.g. `embr_harness/evidence/<GATE>/metrics.json` from a seeded run), never by hand. The verifier re-runs the script.
- Fact classes in prose: VERIFIED, SOURCE-REPORTED, HISTORICAL, DESIGN, UNKNOWN.
