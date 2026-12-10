# Known limitations of V5 (read before trusting it)

1. **The digital twin is not built.** V5 is the engineering harness, knowledge and reference code. All product gates start UNKNOWN.
2. **Not run on a Mac or against real Claude Code.** Harness tests use a fake `claude` binary that emits stream-json; real CLI output may differ in details (event names for rate limits were taken from the docs on 2026-12-04). First Mac run: `harness env`, `harness validate`, a 1-iteration loop with `--minutes 20`.
3. **Settings untested on macOS.** Sandbox and permission rule syntax follow the docs; a rule the CLI rejects would show at startup. `harness env` checks JSON, not CLI acceptance.
4. **Tamper resistance depends on the sandbox** denying reads of `~/.embr-harness`. Without the sandbox, an agent could read the key and forge a signature. The loop's protected-file hash check still catches edits to the harness itself.
5. **Verifier independence is contextual**, same model family. Mechanical checks carry the weight; review gate checks when adding gates.
6. **Geography unresolved.** AOI coordinates, route geometry and DEM coverage are UNKNOWN; GIS hosts were unreachable from the build container. Dataset properties are SOURCE-REPORTED from web pages, not read from files.
7. **PR states inferred** from merge refs (GitHub API unreachable). Confirm with `gh pr view`.
8. **Robot physical parameters**: 17 nulls including mass, COM, inertia, drive topology, friction. Physics results before calibration are illustrative.
9. **Cross-platform determinism**: MuJoCo results may differ slightly between Linux x86 and macOS ARM; the PR #88 marginal test shows thresholds can sit on that edge.
10. **Package versions** were current on 2026-12-04 and will drift; pins are set per gate.
11. **Docs snapshots** are fetched on demand (`research/fetch_snapshots.py`, git-ignored) and go stale; re-fetch before relying on a detail.
12. **No earlier chat transcript**: requirements from earlier conversations exist only where V4 or the recovery doc restate them.
13. **Re-freezing tests.** The chief can run `harness freeze-tests` again after editing a test. The re-freeze is logged in the lock history and makes VERIFIED gates STALE, but nothing stops it. Review `embr_harness/spec/frozen_tests.lock.json` history in each loop branch before you merge.
14. **Sessions are labels.** Verifier independence uses session labels written to the ledger by the agents themselves; the loop runs each iteration as one `claude -p` process, so a chief that delegates to embr-verifier inside the same process gets a separate sub-agent context but the same OS process.
