# V4 audit (read-only, 2026-12-04)

## Inventory (what was uploaded)
| Path | Lines/notes | Role |
|---|---|---|
| `EMBR_EXISTING_ROVER_PR_RECOVERY.md` | P0 recovery brief, gates R0–R7, deliverables under `knowledge/embr/` | still valid in intent; paths outdated |
| `README.md` (top level) | tells you to copy `embr_harness/execution/` and refers to `09_LAUNCH_APPENDIX.md` | **references files not uploaded** |
| `README_START_HERE.md` (top level) | byte-identical to `EMBR_Quail_Ridge_V4/README_START_HERE.md` (md5 145dd981…) | **duplicate** |
| `EMBR_Quail_Ridge_V4/CLAUDE.md` | 2 lines | pointer to constitution, gates, results |
| `install_kit.py` | 26 lines; copies only absent or identical files, dry-run default, refuses symlinks | good design, kept in spirit |
| `embr_harness/CONSTITUTION.md` | rules | merged into V5 constitution |
| `embr_harness/loop.py` | 103 lines; fresh-context runner + evidence evaluator + self-test | partially sound; see findings |
| `embr_harness/prompts/MASTER.md`, `TASK_PACKET.md` | launch prompt, packet | superseded |
| `embr_harness/knowledge/00–18` | 19 dense single-paragraph docs | content partly reused, reorganised |
| `embr_harness/spec/gates.json` | 26 gates, targets demo/full | replaced by 32 gates with executable checks |
| `spec/EVIDENCE_PROTOCOL.md`, `seed_policy.json`, 4 `*.example.json` | protocols, examples | folded into V5 docs/schemas |
| `state/results.json`, `HISTORY.md`, `NEXT_PROMPT_CONTEXT.md` | all results UNVERIFIED | replaced by computed status |
| Missing | `.claude/agents/`, `.claude/skills/`, `embr_harness/execution/`, `09_LAUNCH_APPENDIX.md`, chat transcript, ZIP, CAD | referenced or expected, not present |

## Findings (severity: CRITICAL / HIGH / MEDIUM / LOW; B = blocks a run)
| # | Sev | B | Finding | Evidence | V5 fix |
|---|---|---|---|---|---|
| 1 | CRITICAL | B | `claude --agent embr-lead` (README step 4, loop.py:87) fails: no `.claude/agents/embr-lead.md` exists; README line 19 claims `.claude/agents/` and `.claude/skills/` are included | README_START_HERE.md:8,19; loop.py:87 | six validated agents + nine skills; `harness validate` |
| 2 | CRITICAL | — | Completion trusts `state/results.json`, which any agent can write; the checker verifies fields, a 40-hex string and file hashes, which prove a file exists, not that a test passed at that revision | loop.py `evaluate` | signed re-execution in a clean worktree + independent verifier record; forged-record tests |
| 3 | HIGH | B | Recovery points at `simulation/mujoco` from PR #13; the code is on main at `embr_autonomy/simulation/mujoco` (PR #60) and PR #13 is closed | RECOVERY.md:79–108; knowledge/02 says "draft as displayed" (2026-12-03) | PR_SOURCE_AUDIT with full SHAs; skill embr-repo-recovery |
| 4 | HIGH | — | Loop has no lock, no usage-limit or auth detection, no git checkpoints, and its progress fingerprint includes `results.json`, so writing that file counts as progress | loop.py fingerprint | lock, stream-json parsing, commits + tags, progress excludes state writes |
| 5 | HIGH | — | No protection of the spec/checker from edits by the agent being judged | — | protected globs, PreToolUse guard, deny rules, tamper exit |
| 6 | HIGH | B | Top-level README requires `embr_harness/execution/` and `09_LAUNCH_APPENDIX.md` which were not uploaded | README.md:3 | V5 is self-contained; README_START_HERE has all commands |
| 7 | MEDIUM | — | No sandbox/permission settings shipped; README leaves permission mode to the user (`--mode auto`) | README:9 | settings.json with sandbox, deny list, bypass disabled |
| 8 | MEDIUM | — | Gates are prose assertions with metric names but no commands; an agent decides what "test" means | spec/gates.json | executable check types |
| 9 | MEDIUM | — | Status vocabulary (UNVERIFIED, BLOCKED_EXTERNAL) differs from the brief's UNKNOWN/NOT_STARTED/IN_PROGRESS/PARTIAL/FAILED/BLOCKED/VERIFIED; no reopening | results.json | ledger + computed status incl. STALE |
| 10 | MEDIUM | — | No experiment memory; repeated failures possible | — | `harness exp add/check`, 3-attempt rule |
| 11 | MEDIUM | — | Mass and drivetrain numbers not tied to sources; 4 kg chassis assumption not flagged as implausible | knowledge/06 | registry seed with provenance; worked examples computed |
| 12 | LOW | — | Stray `'` as first line of `knowledge/13_BACKEND_API.md` | file line 1 | rewritten |
| 13 | LOW | — | Knowledge docs are single dense paragraphs; hard to route and load selectively | knowledge/* | layered docs + ROUTING_INDEX |
| 14 | LOW | — | Duplicate README_START_HERE.md at two levels | md5 | single README |

## What V4 got right (kept)
- Installer that never overwrites and defaults to dry run.
- Criterion checks that refuse booleans as numbers and NaN (`criterion`).
- Gate dependency graph with cycle detection and priority ordering.
- Correct statistics example (Wilson 87/100 → 79.0–92.2%, re-computed in V5 tests) and correct ENU→three.js mapping (x, z, −y), re-verified.
- Insistence on reusing the existing rover and on no runtime pose writes.

## Security review
No secrets found in V4 files. Risks were procedural: the README's `--mode auto` without sandbox, agent-writable evidence, and no guard against `git push`/force operations. V4 `loop.py --self-test` passed here (it tests the evaluator only, not the simulator).

## Contradictions
- V4 says "PR #13 (draft)" vs current state closed and superseded.
- README says agents and skills are included vs none present.
- Recovery doc deliverables under `knowledge/embr/` vs V4 knowledge layout without that folder (V5 creates it).
