# PR source audit (VERIFIED by git fetch + test runs in the build container, 2026-12-04)

Method: `git clone https://github.com/HEATRobotics/EMBR-AutoBot`, `git fetch origin pull/N/head:refs/embr-audit/pr-N` for each PR, fork branch fetched from `Thanmay30/EMBR-AutoBot`. Read-only; nothing was pushed, commented or merged. The GitHub REST API was not reachable, so PR **state** is inferred: a `refs/pull/N/merge` ref exists only for open PRs (marked "open (inferred)"). Confirm on the Mac with `gh pr view N --json state,mergedAt,headRefOid`.

| Source | Full SHA | Date · author | State | Scope | Tests here |
|---|---|---|---|---|---|
| upstream `main` | `b5c751fd94420957d58d67257eaeb34b9c277340` | 2026-10-29 "Locked Mujoco version" | — | contains MuJoCo baseline (merge `937d23f`, PR #60) | **141 passed** (Py 3.12.3, MuJoCo 3.17.0, 65 s) |
| PR #13 | `0c8e78a5de9e1f7d1076626e6c37647675e74c6b` | 2026-10-28 Thanmay30 | closed (superseded) | same content as main's baseline but at old path `simulation/mujoco/` | not re-run (content identical to main) |
| fork `Thanmay30:autonomy/mujoco-baseline` | `0c8e78a5de9e1f7d1076626e6c37647675e74c6b` | = PR #13 head | — | — | — |
| epic-19 branch | `12b09013a3ee0e51521c1c06aef8ee127f2662d5` | 2026-10-29 | — | path move to `embr_autonomy/simulation/mujoco` | — |
| PR #84 thermal-bench | `9a4d884abed0c181618c3fb4d888ce461da8845d` | 2026-11-15 Thanmay30 | open (inferred) | new `thermal-bench/` rig: phone scan + 160×120 thermal frame (18 files) | not run (separate package) |
| PR #88 hot rooms | `96b38fe4913d18dd22230235c2d23bda9758ed5d` | 2026-11-22 Thanmay30 | open (inferred) | rooms 1–3, motor twin, heat track (19 files in sim) | 1 failed: `test_heat_track::test_the_histogram_finds_the_hidden_spot` (probe_c 69.891 < 70.0) |
| PR #90 drivetrain | `cd55cbf90a0d5e104c97255979c80426a388bd3b` | 2026-11-21 G. Kiboigo | open (inferred) | four-Maxon drivetrain twin, wheel polarity, ESCON2 feedback at 60 Hz; ROS 2 `embr_drivetrain` | **201 passed** |
| PR #92 thermal stream | `e7d7c112b35aed297303c5e13a694de522f2f9ac` | 2026-11-29 benjamink24 | open (inferred) | Lepton 3.1R / PureThermal 3 streaming, docker (37 files) | **210 passed, 2 skipped** |
| PR #77 | `f6f146f73425a03955cbc8386fe48b5423b09878` | 2026-11-15 | open (inferred) | ODrive capstan config (1 file) | n/a |
| PR #82 | `615bfc4ebc413b0009cb0d386d6fc5e076de61a4` | 2026-11-21 | open (inferred) | CI secrets workflow | n/a |
| PR #85 | `dace64ac27ec7468785ef4f82f39db23798d88ec` | 2026-11-16 | open (inferred) | STM32 CubeMX FDCAN config | n/a |
| PR #87 | `b9cead287b05a00f1229e32a347b93a64d0b774d` | 2026-11-25 | open (inferred) | hadolint / dev workflow | n/a |

## Findings
1. **PR #13 is not the place to work.** V4 told agents to recover `simulation/mujoco` from PR #13. That code is already on main (PR #60) at `embr_autonomy/simulation/mujoco`. Work from main and treat PR #13 as history.
2. **Test-environment artefact.** Initially every PR failed `test_motor::test_headless_does_not_import_viser_or_browser_viewer`: the subprocess imported the *installed* main package instead of the PR checkout. With `PYTHONPATH=$PWD/src` it passes. All gate commands set `PYTHONPATH` from `$EMBR_CHECK_ROOT` for this reason.
3. **PR #88's failure is marginal** (69.891 vs threshold 70.0) and may be platform/float sensitive. Re-run on the Mac before deciding; do not loosen it without the author.
4. **Not available to this build:** the person's Cursor checkout and any local uncommitted results; the SolidWorks archive (143 files, ~269 MB, referenced in `docs/modeling-decisions.md`, not in git); the original chat transcript. Claims about Cursor results are HISTORICAL until re-run.

## Evidence schema for gate R0 (`embr_harness/evidence/R0_source_recovery/pr_source_audit.json`)
Required keys (checked by the gate): `upstream_main_sha`, `pr_heads` (map PR number → `{sha, state, state_evidence, tests}`), `local_checkout` (`{path, head, branch, dirty_files, untracked, notes}` or an explicit statement of why it was not inspected), `selected_baseline` (`{ref, sha, path, reason}`), `access_failures` (list). The gate also needs `baseline_pytest.log`.

The build container's results are in `pr_source_audit.cloud_seed.json` and `cloud_*.log` next to it. They were deliberately not named as the gate expects. On 2026-12-25 Aryan said the code and PRs on GitHub are the right source, so `pr_source_audit.json` was written from GitHub and says that the Cursor copy was not inspected. PR #60 merged as squash commit `937d23f891635420b4d92e122d964f1f3bac3244`.
