# 15 — Verification gates and evidence model

`embr_harness/spec/gates.json` (schema_version 2, protected) defines 32 gates: R0–R3 recovery, 19 product gates for the demo target `G_DEMO`, 8 more for `G_FULL`. Each gate has: id, title, priority, `depends_on`, `inputs` (globs hashed into the record), `checks`, `requires_verifier`, notes.

## Check types
| Type | Passes when |
|---|---|
| `command` | exit code 0 within timeout, also inside pipes (runs in the checked tree; `$EMBR_CHECK_ROOT` set) |
| `pytest` | exit 0, pytest wrote its JUnit report, and its counts meet `min_passed`, `max_failed`, `max_skipped` |
| `metrics` | the check's own command writes the JSON file and its fields meet thresholds; a file that was already there is set aside first (`min`/`max`/`eq`; booleans never compared numerically) |
| `files` | required files exist and are non-empty; `json_keys` are present and filled (`may_be_empty`, `json_types`, `json_patterns` refine this) |
| `forbid_regex` | at least one file was read and none matches, except `allow_files` (NO_QPOS, NO_ORACLE, NO_GEO_HARDCODE) |
| `require_regex` | at least one match (e.g. full 40-hex SHAs in the PR audit) |

Every `inputs` glob must also match a file, or the gate fails: otherwise a change there could never reopen it.

## Where a gate's numbers come from
`python -m embr_twin.checks.gate_metrics <GATE>` runs `measure()` in `embr_twin/checks/metrics/<gate in lower case>.py`. It must
measure the checked-out code. Since 2026-12-26 every gate that has a `metrics` check has one, and an acceptance test; a gate without one
fails with exit 3. What is not there to be measured gives `null`, never 0: the four gates for learned drivers wait for released policies
(names in `embr_twin/checks/learned.py`), `G_imagery` for a photo (`embr_twin/checks/metrics/g_imagery.py` says in which form).
`R2_three_room_thermal` needs the rooms of the rover team's pull request 88: `embr_twin/checks/rooms.py` says how to get them.
`measured_on` names the system. Results so far: `state/handoffs/2026-12-26_gate_tests.md`.

## Status computation (`harness status`)
VERIFIED = a signed record exists whose HMAC is valid, whose gate-definition hash, input hashes and frozen-test hashes equal the current ones, and whose dependencies are VERIFIED. If any differ → STALE (reopened). Otherwise the ledger state (IN_PROGRESS, BLOCKED, FAILED, PARTIAL) or UNKNOWN/NOT_STARTED. Target gates aggregate their dependencies.

## Producing VERIFIED
1. Work is committed. 2. `embr-verifier` (own task, role verifier, different session from the builder) writes `state/verifications/<GATE>.json` with PASS for that commit. 3. The gate is nominated. 4. The loop runs `harness verify`: creates a detached worktree at the commit, checks frozen tests, runs all checks with `EMBR_CHECK_ROOT` set to the worktree, validates the verifier record, and signs the result with the per-repository key in `~/.embr-harness/keys/` (outside the repo, denied to the sandbox). 

## Tests that prove the harness itself (`embr_harness/tests`)
Forged records (no or bad signature) are not VERIFIED; editing a gate, an input or a frozen test reopens a VERIFIED gate; missing verifier record or same-session verifier fails; metrics thresholds fail properly; forbid-regex catches violations; verification uses the committed tree, not the dirty working copy; the loop handles progress, no-progress, tamper, usage limit, hang, forged nomination; refuses main and bypassPermissions; lock and dirty-tree checks; guard hook blocks protected edits and dangerous commands.

## Changing a gate
Only the person edits `gates.json` (protected). Agents write `state/proposals/<GATE>.md` with evidence. After an edit, affected gates become STALE automatically.
