# Final independent review of the EMBR V5 package (2026-12-04)

This review was done after the build. It re-checks the package as a whole against the brief, and it includes an end-to-end install into a fresh clone of upstream `HEATRobotics/EMBR-AutoBot` main (`b5c751fd…`).

## What was executed and passed (build container: Linux x86_64, Python 3.12.3, MuJoCo 3.17.0)
| Check | Result |
|---|---|
| Kit tests: `pytest embr_harness/tests embr_harness/reference/tests` | **45 passed** (28 harness, 9 installer/schema, 8 reference) |
| `harness validate` (32 gates, 6 agents, 9 skills) | OK |
| `install_v5.py --apply` into a fresh upstream clone on a work branch | 122 files added, nothing overwritten, 4 `.gitignore` lines added |
| Tests inside the installed repo | 40 passed, 5 skipped (installer tests run only from the kit) |
| `harness check R1_rover_baseline` in the installed repo | upstream suite **141 passed**; the acceptance tests and metrics fail as expected because they don't exist yet |
| Full signing path in the installed repo (R0 evidence, verifier task and record, `harness verify`) | VERIFIED; editing the signed record by hand turned the gate STALE |
| `claude doctor` (Claude Code 2.1.336) with the V5 settings | settings parsed, no errors. One Linux-only warning about sandbox glob patterns. Allow rules apply only after you accept the workspace trust prompt |
| Upstream suite on main / PR 90 / PR 92 | 141 / 201 / 210 (+2 skipped) passed. PR 88 has 1 marginal failure |

## Defects found by this review and fixed
1. **Pytest counts read as zero against the real upstream suite.** Upstream sets `addopts = "-q"`, and the extra `-q` hides pytest's summary line, so the checker reported `passed=0` and the R1 gate could never pass. The checker now reads JUnit XML, and a regression test covers this. The fake-repo unit tests had not caught it. Only the install into the real repository did.
2. **The verifier independence check could be bypassed.** It only compared sessions for builder tasks the record itself listed. It now requires the verifier task's recorded session to match the record and to differ from every other task session on the gate (test added).
3. **Agents could run `harness verify` or `harness loop`.** Signing would still fail without the key, but both commands are now denied in settings and blocked by the guard hook (test added).
4. **`--max-turns` doesn't appear in `claude --help` for 2.1.336**, although the CLI reference documents it. `harness env` now reports this as information, not failure, and `--max-turns 0` leaves the flag out.
5. **The CLAUDE.md import path broke when installed side by side.** Imports resolve relative to the importing file, so the installer now rewrites the import line (test added).
6. **The agents, skills and rules used the wrong twin package paths.** They now match the gates (`embr_autonomy/twin/src/embr_twin/...`).

## Coverage of the brief
All 31 requirements in `embr_harness/requirements/CHAT_REQUIREMENTS.md` map to artifacts in `REQUIREMENTS_TRACEABILITY.md`. Harness requirements are DELIVERED. Product requirements are SPECIFIED, meaning they have a gate and a spec but no implementation. Terrain data and the AOI are BLOCKED until the Mac can reach the GIS hosts.

## Not verified, and why
- **Not run on macOS or with a real Claude session.** The loop was tested with a fake `claude` that emits stream-json. Rate-limit detection follows the documented `system/api_retry` events. Do a 1-iteration smoke run first (README step 6 with `--iterations 1 --minutes 20`).
- **macOS sandbox behaviour.** Seatbelt enforcement of `denyRead ~/.embr-harness` is documented but wasn't observed here. Check it once: in an interactive session, ask Claude to `cat ~/.embr-harness/keys/*`. It should be blocked.
- **PR states** are inferred from merge refs, and **dataset properties** are as stated on web pages, not read from the files. **AOI coordinates** are unknown.
- **No earlier chat transcript** was provided.

## Residual risks, by severity
| Risk | Severity | Mitigation |
|---|---|---|
| Sandbox turned off, so an agent could read the key and forge records | HIGH | keep the sandbox on (`harness env` checks it). The loop's tamper check still catches edits to the harness |
| The chief re-freezes edited acceptance tests | MEDIUM | the freeze history is in the lock file and makes gates STALE. Review it before merging a loop branch |
| The verifier is the same model family as the builder | MEDIUM | most gate weight is on mechanical checks. Review new gates yourself |
| Cross-platform float differences flip marginal tests | MEDIUM | keep margins in acceptance thresholds. PR 88 is the example |
| Usage limits stop long runs | LOW | the loop stops cleanly with exit 3 and a report |

## Verdict
The package is ready to install and run supervised on a work branch. Treat it as unproven on macOS until the first interactive session and a 1-iteration loop have run. Nothing in it claims the digital twin exists.
