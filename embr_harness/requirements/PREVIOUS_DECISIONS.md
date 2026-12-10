# Decision log (append-only; newest last)

| Date | Decision | Why | Evidence |
|---|---|---|---|
| 2026-12-04 | Work from upstream main `embr_autonomy/simulation/mujoco`, not PR #13 | PR #13 closed; its content merged via PR #60 | knowledge/embr/PR_SOURCE_AUDIT.md |
| 2026-12-04 | VERIFIED only via signed re-execution in a clean worktree + independent verifier record | V4's agent-writable results.json could be forged | tests/test_harness.py forged-record tests |
| 2026-12-04 | One chief + 5 specialists, no agent teams, no nesting | cost and context-fragmentation evidence | 01_AGENT_ARCHITECTURE |
| 2026-12-04 | Curator duties belong to the chief | needs integration context | 01_AGENT_ARCHITECTURE |
| 2026-12-04 | Stay on MuJoCo 3.17.0 | upstream pin `<4`; 4.x untested | 07_MUJOCO_SIMULATION |
| 2026-12-04 | Reject 4 kg chassis mass for the twin | drive parts alone ≈ 5.8 kg | MANUFACTURING_PARAMETER_REGISTRY |
| 2026-12-04 | Local ENU frame (EPSG:2955 + CGVD2013, to confirm) shared by physics and UI; three = (x, z, −y) | float32 precision; one terrain artifact | 05_TERRAIN_NORMALIZATION, reference tests |
| 2026-12-04 | Web mission UI (R3F) for operators, Viser kept for developers, no Cesium in demo | parity and simplicity | 14_FRONTEND_DESIGN |
| 2026-12-04 | Gate commands set PYTHONPATH from `$EMBR_CHECK_ROOT` | subprocess tests imported installed package | PR_SOURCE_AUDIT finding 2 |
| 2026-12-04 | Loop never uses bypassPermissions; acceptEdits + sandbox | person's instruction; safety | settings.json, loop test |
