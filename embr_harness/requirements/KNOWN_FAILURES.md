# Known failures and pitfalls (append-only)

| Date | Where | Symptom | Cause / status |
|---|---|---|---|
| 2026-12-04 | PR #88 `test_heat_track::test_the_histogram_finds_the_hidden_spot` | probe_c 69.891 < 70.0 on Linux/Py3.12/MuJoCo 3.17.0 | marginal threshold, possibly platform-sensitive; re-run on Mac |
| 2026-12-04 | PRs 88/90/92 `test_motor::test_headless_does_not_import_viser_or_browser_viewer` | subprocess failure | environment: installed main package shadowed checkout; fixed with `PYTHONPATH=$PWD/src` |
| 2026-12-04 | V4 kit | `claude --agent embr-lead` fails | `.claude/agents/` and skills referenced but absent in V4 |
| 2026-12-04 | V4 kit | recovery path `simulation/mujoco` | outdated; code lives at `embr_autonomy/simulation/mujoco` |
| 2026-12-04 | Build container | LidarBC, City of Kelowna GIS, OSM/Overpass, NRCan STAC, GitHub API unreachable (proxy 403/JS) | do these on the Mac |
| 2026-12-04 | Harness dev | loop lock in `state/` made the tree dirty | lock moved to `.git/embr-loop.lock` |
| 2026-12-04 | Harness dev | nominations.json counted as progress | loop consumes and deletes it; git-ignored |
| 2026-12-04 | Harness pytest check vs upstream suite | `passed=0` although 141 passed | upstream `addopts = "-q"` plus `-q` hides the summary line; checker now reads JUnit XML (test added). Found by installing V5 into a clone and running `harness check R1_rover_baseline` |
| 2026-12-04 | Verifier independence check | relied on `builder_tasks` listed by the record's author | now requires the verifier task's recorded session to match the record and differ from every other task session on the gate (test added) |
| 2026-12-22 | PR #88 `test_heat_track` | 69.891 < 70.0 | EXPLAINED: the test reads the frame after the state change; the frame on which the change happens reads 70.119. Fix in `state/proposals/upstream_pr88_transition_frame.patch` (for the PR's author) |
| 2026-12-22 | Rover start placement | rover dropped, slid or tipped; first pose estimate up to 1.74 m off | FIXED: `sim/reset.py` places it on its wheels, `checks/reset_audit.py` checks it |
| 2026-12-22 | Prior `quail_ridge_v0` | logs float, loose rocks roll away | FIXED in `quail_ridge_v1` and `quail_ridge_dtm_v1`; v0 kept unchanged so old results can be reproduced |
| 2026-12-22 | Gate checks | 7 `forbid_regex` checks match zero files and 27 metrics checks run `test -f`, so they can pass without checking anything | protected files; fix proposed in `state/proposals/checker_vacuous_passes.patch` |
| 2026-12-22 | Search mission | remembered spot is up to 2 m off after turning, because wheel slip is not visible to the sensors | approach needs a recent thermal look, otherwise it drives a full pass through the remembered place |
| 2026-12-22 | LiDAR scan matching for pose | too few returns on open slopes | tried and dropped; do not repeat without a wider or 3D scan |
