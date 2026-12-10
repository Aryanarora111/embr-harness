# EMBR — Existing Rover, Draft PR Recovery and Three-Room Thermal Integration

**Audience:** ChatGPT Work research team and Claude Code master orchestrator.  
**Priority:** P0 — source recovery before any replacement robot or new terrain integration.  
**Date:** 2026-12-03.  
**Purpose:** Reuse the existing EMBR rover and working MuJoCo/thermal simulation in the Upper Cascades–Quail Ridge digital twin. This supplements the V4/V5 engineering harness and overrides any assumption that the rover must be built anew.

## 1. Non-negotiable objective

Build the new platform around the best verified existing EMBR implementation. Recover the actual model, dynamics, actuator mapping, sensors, thermal three-room environment, and relevant teammate changes. Preserve them as reproducible regression fixtures. Then separate the robot from its indoor world and attach the same robot to the normalized outdoor terrain pipeline. A greenfield application does not imply greenfield robot physics.

Do not substitute a generic rover, reconstruct the body from a screenshot, claim the proxy is full manufacturing CAD, or automatically merge unrelated draft PRs. Do not change upstream branches, post comments, approve, publish or merge pull requests without explicit authorization.

## 2. Source inventory and verified facts

| Source | Role | Evidence status |
|---|---|---|
| [HEATRobotics/EMBR-AutoBot](https://github.com/HEATRobotics/EMBR-AutoBot) | Upstream project, including teammate changes | Public repository / PR list observed |
| [PR #13](https://github.com/HEATRobotics/EMBR-AutoBot/pull/13) | Original draft MuJoCo baseline by Thanmay30 | PR description and changed-file listing inspected |
| [PR #84](https://github.com/HEATRobotics/EMBR-AutoBot/pull/84) | Separate lab rig for phone scan and 160×120 thermal frame | Title and author observed; diff not yet retrieved |
| [PR #88](https://github.com/HEATRobotics/EMBR-AutoBot/pull/88) | Thermal test in three rooms by Thanmay30 | Title and author observed; diff not yet retrieved |
| [PR #90](https://github.com/HEATRobotics/EMBR-AutoBot/pull/90) | Wheel directions and 60 Hz feedback | Title observed; diff not yet retrieved |
| [PR #92](https://github.com/HEATRobotics/EMBR-AutoBot/pull/92) | Thermal streaming by benjamink24 (Ben) | Title and author observed; diff not yet retrieved |
| [Fork](https://github.com/Thanmay30/EMBR-AutoBot) | Original simulation branch and potentially newer branches | Original branch named in PR #13; verify current refs |
| Existing local Cursor checkout | Potentially newer terrain, robot and RL work | Must inspect locally; not accessible from this chat |
| Team CAD, drawings, BOM, sensor datasheets | Physical manufacturing reference | Availability and revision unknown |

PR #13 is based on `Thanmay30:autonomy/mujoco-baseline`; the original description identifies commits `168ddfb`, `706f050`, and `e25dbd0`. It reports 96 passing tests at an earlier revision, a contact-driven track-roller approximation, a Viser viewer and headless scenarios. The earlier implementation uses primitive geometry and visual-only tread; it is not a validated belt model or full imported CAD. Its assumed physical and thermal parameters are not measured hardware values. This is historical evidence, not a current test result.

The newer PR listings were observed on 2026-12-03, but their full pages/diffs were not accessible in the research session. Do not invent their contents, relationships, merge status, current branch names or whether Ben's changes are already incorporated. Establish these by fetching the refs. The user states the rover body, physics and three-room thermal setup already exist; treat that as the recovery target, not proof of exact code behavior.

## 3. Retrieve exact revisions safely

Prefer an isolated clone separate from the active Cursor checkout. On the Mac, with Git and optionally authenticated GitHub CLI installed:

```bash
mkdir -p "$HOME/embr-source-audit"
cd "$HOME/embr-source-audit"
git clone https://github.com/HEATRobotics/EMBR-AutoBot.git upstream
cd upstream
git remote -v
git fetch origin --prune
# Use namespaced local refs to avoid overwriting normal branches.
for pr in 13 84 88 90 92; do
  git fetch origin "refs/pull/$pr/head:refs/embr-audit/pr-$pr" || {
    printf 'PR %s unavailable; record and investigate\n' "$pr" >&2
  }
done
git for-each-ref --format='%(refname) %(objectname)' refs/embr-audit/
```

If access requires authentication, use the user's existing authorized GitHub login; never copy tokens into logs or MD files. Work may use the GitHub connector or supported browser tools for read-only research. If a PR head is unavailable, inspect the PR metadata for its head repository and branch, and fetch that exact source with permission. Do not silently replace it with `main`.

Optional metadata inspection (requires `gh`):

```bash
mkdir -p ../metadata
for pr in 13 84 88 90 92; do
  gh pr view "$pr" --repo HEATRobotics/EMBR-AutoBot \
    --json number,title,state,isDraft,author,baseRefName,headRefName,headRefOid,headRepository,commits,files,url \
    > "../metadata/pr-$pr.json" || echo "Metadata unavailable: $pr"
done
```

Record full commit SHAs, base refs, authors, timestamps, status, dependencies and diff paths in the research registry. Compare the PR base commit and merge base; do not mistake changes inherited from the base for PR-authored changes. Use `git log`, `git show`, `git diff` and `git merge-base` on pinned refs. Inspect current upstream `main` too for changes already incorporated. Search all relevant open and closed PRs for later mechanical or thermal improvements. Review PR comments where accessible and distinguish proposed changes from actual code.

Create isolated worktrees as necessary, e.g.:

```bash
git worktree add --detach ../pr88 refs/embr-audit/pr-88
```

If an existing local project has uncommitted changes, record `git status --short`, `git diff --stat`, `git log -10 --oneline` and inspect without resetting, stashing or overwriting user work. Inventory large assets, Git LFS pointers and submodules before assuming files are available. Download missing private assets only through authorized access.

## 4. Recover the rover, not merely its appearance

Known starting paths from PR #13 (verify against newer revisions):

- `simulation/mujoco/README.md`
- `simulation/mujoco/docs/modeling-decisions.md`
- `simulation/mujoco/pyproject.toml`
- `simulation/mujoco/src/embr_local_sim/model.py`
- `simulation/mujoco/src/embr_local_sim/articulated.py`
- `simulation/mujoco/src/embr_local_sim/assets.py`
- `simulation/mujoco/src/embr_local_sim/controls.py`
- `simulation/mujoco/src/embr_local_sim/lidar.py`
- `simulation/mujoco/src/embr_local_sim/observation.py`
- `simulation/mujoco/src/embr_local_sim/mission.py`
- `simulation/mujoco/src/embr_local_sim/capstan.py`
- `simulation/mujoco/src/embr_local_sim/bundled/assets/manifest.yaml`
- `simulation/mujoco/src/embr_local_sim/bundled/scenarios/`

Use targeted searches for MJCF generation, XML includes, mesh assets, materials, inertial properties, contacts, friction, gears, actuator limits, joint axes, keyboard mapping, camera mounts, sensor transforms and the simulation runner. The original model may be generated in Python rather than stored as a standalone XML file. Export the assembled model only if useful; preserve the generator and configurations as canonical if that is how the project works.

For each competing implementation, produce a comparison table:

`revision | model generator | geometry | collision model | mass/inertia | actuators | drive signs | thermal interfaces | tests | known limitations | recommended reuse`

Never combine a visual body from one revision with actuator indexing from another without a compatibility audit. Choose a coherent baseline, then port discrete improvements after testing them individually. Use a new local integration branch, not upstream main. Record origin commit(s) for each imported component. Verify whether #90 fixes a defect relevant to the selected rover morphology; do not blindly apply a four-wheel change to an articulated roller model. Determine whether #92 targets hardware streaming, simulation, or both before integration.

## 5. Recover and run the existing three-room fixture first

Read PR #88's actual README, changed files, launch scripts, model assets, configuration and tests. Determine its relationship to #84 and #13. Inspect Ben's #92 changes and other teammate changes for compatibility. Do not assume thermal data format, frame timing, coordinates, temperature units or transport until inspected.

For historical PR #13, the documented commands were:

```bash
cd simulation/mujoco
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e '.[test]'
python -m pytest
embr-local-sim headless --steps 200 --scene basic --seed 1
embr-local-sim headless --steps 80 --scene grove --morphology tracks --seed 1
embr-local-sim launch
```

These are historical commands; discover the exact commands for the chosen newer branch. Use a separate environment per incompatible revision. Run tests on a laptop-friendly headless path before opening the viewer. Record command, working directory, dependencies, commit, seed, exit code and raw result. Preserve any existing successful thermal-room run, including frames, event logs and model provenance, as a regression fixture. If unavailable, explain the missing input rather than creating a fake passing fixture.

Verify independently:

- Existing rover loads and settles on its collision geometry.
- Forward/reverse and left/right movement are physically correct for its morphology, including corrected actuator signs.
- Braking and reset behave correctly; normal motion has no root-pose writes.
- Thermal setup reproduces the three-room behavior actually defined by #88, including its thermal source placement, frame generation or replay, alignment and output format as supported by code.
- Thermal observations change appropriately with scene, orientation and position under the implemented sensor model. Do not assume occlusion or radiometry is implemented: test it and document limitations.
- Any live thermal stream is compatible with the sensor adapter, timestamps, dimensions, invalid-value handling and units; recorded frames are replay inputs, not automatically a response to new robot positions.
- Viewer shows the actual simulation state. A running server alone does not prove movement or thermal correctness.

## 6. Canonical rover package and normalized parameters

Extract/reuse a world-independent robot factory or model fragment. Proposed interfaces (adapt names to existing architecture):

```text
RobotDefinition + RobotParameters + AssetManifest
  -> RobotFactory
  -> model fragment / MJCF generator
  -> world assembly (robot + environment + sensors)
  -> MuJoCo compiled model
  -> actuator/sensor adapters
```

Keep the indoor three-room world and outdoor Quail Ridge world separate. Use shared robot assets, morphology, joint/actuator naming and sensor mount transforms. Keep robot revision fixed when comparing indoor/outdoor tests. Preserve collision geometry independent of render detail. If higher-quality CAD exists, register it with the original revision and use it for visual geometry and verified dimensions; do not replace a working collision model without testing dynamics.

For every physical parameter record original value/unit, SI conversion, coordinate frame, revision/source, uncertainty, provenance and calibration state. Use metres, kilograms, seconds, radians internally; inertia in kg·m²; torque in N·m. Explicitly distinguish measured, CAD, datasheet, team documentation, inferred, provisional and unknown. Validate positive mass, physically valid inertia and correct coordinate transforms. Do not apply unit conversion twice. Preserve source mesh axes, scale and pivot information. Compare model geometry against source dimensions; list mismatch rather than assuming accuracy. Avoid double-counting inertia through both explicit inertial elements and geometry density.

Thermal values must preserve original units and conversion provenance (e.g. Kelvin vs Celsius or raw sensor counts); do not map arbitrary colors to physical temperature. Preserve timestamp and frame transforms. Verify camera orientation and intrinsics only where available.

Suggested registry fields: `parameter_id, value_si, unit_si, value_original, unit_original, frame, source_ref, source_revision, conversion, provenance, uncertainty, calibration_status, used_by`.

## 7. Integrate into the Quail Ridge digital twin

The intended system is:

```text
Existing EMBR model + existing proven actuator/sensor logic
                     |
        reusable world/model assembly
           /                         \
three-room thermal fixture       real Quail Ridge heightfield
           |                         |
         regression               scenario obstacles/friction
                                     |
                           identical rover physics
                                     |
                          sensor adapters / MissionView
                                     |
                        planner / controller / safety
                                     |
                               actuator commands
                                     |
                  actual MuJoCo snapshots -> God View
```

Do not simply overlay a robot graphic on a terrain texture. Build the real terrain collision surface from canonical geographic metadata, preserving metre scale, local origin, axes and elevation offset. Resolve spawn height via terrain sampling and physical settlement; use pose initialization only at reset. Keep physics and visualization aligned through the shared frame. Test small non-flat patches before extending to the full corridor. Separate real elevation/imagery from synthetic obstacles, friction, soil and hotspot placement. Retain the known indoor test world permanently.

Adapt thermal observations through a common interface that can accept simulated outdoor hotspots, indoor synthetic observations, authorized recorded frames and later live hardware readings. A synthetic outdoor field must be labeled as an approximation; no hidden hotspot coordinates or simulator truth in autonomous inputs. Keep truth in scenario generation, sensor simulation, evaluation and debug only. The real thermal streaming path should remain optional on the Mac until hardware is available.

Reuse existing manual controls, safety, mission states and RL infrastructure if compatible. Do not change observation/action/reward contracts without versioning; preserve useful checkpoints and refuse incompatible policy loading. Before resuming PPO/SAC, verify physical and sensor regressions, action signs, fixed-seed baseline, normalization and reward. Later use the same versioned model for scenario and Monte Carlo batches, keeping probabilities conditional on uncalibrated assumptions.

## 8. Agent ownership and handoffs

**Master / God Agent:** Own source selection, integration order, architecture compliance, gate decisions and state updates. Do not accept inherited claims without current evidence.

**Repository research agent (read-only):** Fetch PR metadata, pinned revisions, diffs and local source inventory. Determine ancestry and overlap; report exact source paths and access blockers. No merges or production edits.

**Mechanical / simulation builder:** Recover selected rover body, factory, actuator/collision definitions and model registry. Preserve the indoor fixture; adapt only the world assembly for terrain. Change only owned files. Report diffs and migration compatibility.

**Thermal research / integration specialist:** Inspect #84/#88/#92 and thermal interfaces. Establish frame types, mounts, transport, timestamps, units and limitations. Propose adapter design; implement only after master approval of scope. Preserve original fixtures.

**Testing agent:** Run historical tests and targeted baseline/thermal/drive/terrain regression tests; create tests for missing behavior. Do not weaken requirements or patch production code to make a test pass.

**Independent verifier:** Reproduce source-recovery evidence, compare compiled model and actuator behavior in both worlds, verify no teleportation or oracle leakage, check that the frontend represents real state. Return PASS, PARTIAL, REJECT or BLOCKED with evidence; do not implement fixes.

Use one writing agent at a time for overlapping files. Researchers can work in parallel. Each task gets a short scope, allowed/forbidden paths, exact acceptance tests and handoff. Use isolated worktrees for independent writers. Keep handoffs on disk and have the master reconcile contradictions before integration. Load this document and relevant domain MDs only for the task at hand.

## 9. Acceptance gates (proposed additions to V5)

| Gate | Required evidence | Depends on |
|---|---|---|
| R0: Source recovery | Full pinned revisions, source inventory, explicit access failures, ancestry/diff comparison | none |
| R1: Rover baseline | Successful build, tests, physical forward/reverse/turn/brake traces; canonical model revision and registry | R0 |
| R2: Three-room thermal | Exact recovered scenario runs; thermal observations and regression evidence; limitations recorded | R0, R1 |
| R3: Teammate changes | Each relevant correction reviewed, tested, accepted or rejected with reason; no regression | R0, R1, R2 |
| R4: Reusable model | Same versioned robot definition compiles in original fixture and new world; actuator/mount mappings verified | R1, R2, R3 |
| R5: Outdoor physics | Real metric terrain crop, settlement, climb/descent and cross-slope tests, collision and traction effects, no runtime root teleport | R4, terrain normalization |
| R6: Outdoor thermal | Sensor-like hotspot readings through common adapter; no oracle input; documented approximation | R4, R5 |
| R7: God View parity | Robot geometry and pose match physics; shared terrain coordinates, live telemetry and replay verified | R5, R6 |

Statuses start UNKNOWN until evidence exists. A failed or missing newer PR is not permission to fabricate its behavior. Preserve a verified earlier baseline if newer code cannot run. Record the gap and keep independent work moving. Every VERIFIED gate references raw logs, artifacts, full revision, exact commands and independent verification. Reopen affected gates after model changes.

## 10. Required deliverables

Create these within the V5 knowledge/state structure (map paths to its canonical conventions, avoiding duplicate sources of truth):

- `knowledge/embr/PR_SOURCE_AUDIT.md` — source revisions, ancestry, diffs, PR evidence, selected baseline.
- `knowledge/embr/ROVER_MODEL_RECOVERY.md` — file-level inventory, reusable factory and geometry, model limitations.
- `knowledge/embr/THREE_ROOM_THERMAL_BASELINE.md` — exact recovered setup, run instructions, sensor model, fixtures and limitations.
- `knowledge/embr/TEAMMATE_CHANGE_RECONCILIATION.md` — Ben's and other contributors' changes, compatibility and integration decisions.
- `knowledge/embr/MANUFACTURING_PARAMETER_REGISTRY.md` plus machine-readable registry.
- `knowledge/embr/QUAIL_RIDGE_MODEL_INTEGRATION.md` — indoor/outdoor model assembly and coordinate/sensor contracts.
- Raw baseline logs and regression fixtures, with pinned commit/config hashes.
- Updated dependency gates and `NEXT_PROMPT_CONTEXT.md`.

## 11. Final instruction to Work and Claude

Work: research and improve the recovery/integration plan using the actual PRs and any uploaded code/CAD; populate the knowledge files with findings, not just task instructions. If you cannot retrieve a PR or asset, identify the precise missing ref or file and provide a reproducible local retrieval procedure. Do not claim to have executed hardware or local simulation when you have not.

Claude: execute this recovery path before building replacement robot or thermal modules. Preserve all verified existing behavior. Build the new Quail Ridge application around the recovered EMBR implementation. The goal is a better, geographically grounded engineering twin of our existing robot, with future physical calibration, not a new generic simulated robot.

## Sources and further references

- [Original draft PR and run instructions](https://github.com/HEATRobotics/EMBR-AutoBot/pull/13)
- [Original changed-file inventory](https://github.com/HEATRobotics/EMBR-AutoBot/pull/13/files)
- [Team pull request index](https://github.com/HEATRobotics/EMBR-AutoBot/pulls)
- [GitHub CLI: gh pr view](https://cli.github.com/manual/gh_pr_view)
- [Git worktree documentation](https://git-scm.com/docs/git-worktree)
- [MuJoCo XML reference](https://mujoco.readthedocs.io/en/stable/XMLreference.html)
