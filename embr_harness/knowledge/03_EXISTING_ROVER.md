# 03 — Existing rover (index)

The existing rover and its sources are documented in `knowledge/embr/`:
- `PR_SOURCE_AUDIT.md` — every source with full SHA, state and test result (VERIFIED 2026-12-04).
- `ROVER_MODEL_RECOVERY.md` — what `embr_local_sim` contains, its assumptions, proxy vs CAD scale.
- `THREE_ROOM_THERMAL_BASELINE.md` — PR #88 rooms as a regression fixture.
- `TEAMMATE_CHANGE_RECONCILIATION.md` — overlapping PRs and how to reconcile them.
- `MANUFACTURING_PARAMETER_REGISTRY.md` — the 62-parameter seed with provenance.
- `QUAIL_RIDGE_MODEL_INTEGRATION.md` — putting the rover on Kelowna terrain.

One-line summary: the MuJoCo simulator is already on upstream main at `embr_autonomy/simulation/mujoco` (PR #60); PR #13 is closed history. Build the twin around it, never instead of it.
