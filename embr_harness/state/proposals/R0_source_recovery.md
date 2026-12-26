# Proposal: checks that can pass without checking anything

Status: APPLIED 2026-12-25 with Aryan's approval, in a stricter form: there are no `allow_no_files`, `allow_committed` or
`nullable_keys` opt-outs, and `local_checkout` must still be filled in. See `knowledge/15_VERIFICATION_GATES.md`. Below is the
original proposal of 2026-12-22, whose patch file is gone (applied with
`git apply` to `harnesslib/checker.py` and adds `embr_harness/tests/test_checker_proposal.py`).
Tested in a throwaway worktree: 53 harness tests pass with the patch; on the current checker 7 of the 8 new tests fail.
The tests are rebuilt from the audit's description, not the audit's originals.

| Defect today | Effect | Proposed rule |
|---|---|---|
| `forbid_regex` passes when its glob matches no file. 7 checks do this now: `G_robot_reusable`, `G_terrain_patch`, `G_terrain_reuse`, `G_physics_terrain`, `G_sensors`, `G_classical`, `G_mission`. Their globs point at `embr_autonomy/twin/src/embr_twin`, the code is in `embr_twin`. | "No oracle in autonomy" and "no pose writes" are green without a file being read | No matching file is a failure unless the check sets `allow_no_files` |
| `files` treats `[]` and `null` as a missing key | R0 rejects a truthful `"access_failures": []` | Absent key or empty string fails. `[]` is a valid statement unless listed in `nonempty_keys`. `null` only for `nullable_keys`. Optional `json_types` and `json_patterns` |
| All 27 `metrics` checks run `test -f metrics.json` | A hand-written or old file passes | The checker deletes the file first; the command must produce it. `allow_committed` opts out |

## Changes to `spec/gates.json` that go with it (needs the owner)
1. Point the seven globs at the directory where the code is, or move the code. Recommended: `embr_twin/**/*.py`, with
   the same `allow_files` roles (`sim`, `scene`, `eval`, `rl/env.py`, `checks`, `viz`, `api`, `sensors`, `tests`).
2. `R0_source_recovery.audit_json`: `nullable_keys: ["local_checkout"]`, `json_types: {"access_failures": "array", "pr_heads": "object"}`,
   `json_patterns: {"upstream_main_sha": "[0-9a-f]{40}"}`.
3. `R1_rover_baseline.metrics.cmd`: `python -m embr_twin.checks.r1_baseline`. It drives the upstream simulator, computes the six
   numbers from the trajectories and records the simulator source hash.
4. The other 26 metrics commands need a generator each. Until one exists the gate should read UNKNOWN, not PASS.
