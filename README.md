# EMBR: digital twin of HEAT Robotics' wildfire rover

The team's existing MuJoCo rover on real ground between the UBC Okanagan campus and Quail Ridge, with autonomy, scenario
odds, policy training, a mission-control dashboard, and a harness that lets Claude Code work through the goals.
Simulation only. The physical rover is not built yet, so its values are estimates from the CAD.

- **Continue the work, on any machine or account: [HANDOFF.md](HANDOFF.md).** Cursor and others: [AGENTS.md](AGENTS.md).
- **What is left, with commands: [ROADMAP.md](ROADMAP.md).** Original goals, done and not done: [GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md).

```bash
python -m embr_twin check   # every part of the chain once, headless, about 3 minutes
./run_demo.sh               # the dashboard
python -m embr_twin --help  # missions, odds, training, measured rover values
```

- Setup and first run: [README_START_HERE.md](README_START_HERE.md)
- Open risks: [FINAL_INDEPENDENT_REVIEW.md](FINAL_INDEPENDENT_REVIEW.md), `embr_harness/audit/KNOWN_LIMITATIONS.md`
- Knowledge base entry point: `embr_harness/knowledge/ROUTING_INDEX.md`
- **Quail Ridge terrain, world model, training and visuals:** [embr_twin/README.md](embr_twin/README.md)
- **Status of every original goal (V4 gates, R0-R7):** [GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md)
- **What's next, and what each step needs:** [ROADMAP.md](ROADMAP.md)
- Original inputs (V4 kit, existing-rover PR recovery plan): [docs/original_inputs/](docs/original_inputs/)

| Real Quail Ridge AOI (Copernicus 30 m) | Rover on a real patch in MuJoCo | Live 3D viewer (Viser) |
|---|---|---|
| ![AOI](media/aoi_map.png) | ![MuJoCo](media/mujoco_rover.png) | ![Viser](media/viser_viewer.png) |
| **Sampled forest: trees, rocks, logs** | **Belief map vs true terrain** | **Terrain patch (3D)** |
| ![Forest](media/mujoco_forest.png) | ![Belief vs truth](media/scene_belief_vs_truth.png) | ![Patch](media/patch_3d.png) |

![Baseline driving to a goal on Quail Ridge terrain](media/drive.gif)

## What's in it
- `embr_harness/`, `.claude/`, `CLAUDE.md`, `install_v5.py`: the V5 Claude Code harness kit
  (constitution, gates, agents, skills, knowledge base, signed-evidence runner).
- `embr_twin/`: the twin, built on the existing rover (upstream `embr_local_sim`, unchanged):
  - `geo/` real terrain (Copernicus GLO-30, EPSG:2955, hashed), `rover/` swappable drivetrain presets,
  - `sim/` rover on a heightfield, `scene/` probabilistic world (terrain error, trees, rocks, logs,
    blocked trail, friction, hotspots, sensor noise; every parameter has a basis and an estimation plan),
  - `rl/` Gymnasium env with sensor-only observations, GNSS + odometry estimator, safety
    supervisor, classical baseline, hybrid, PPO/SAC trainer, `montecarlo.py` (Wilson CIs, paired McNemar),
  - `mission/` hot-spot search, `forecast/` scenario odds, `logs/` drive log format,
  - `api/` server and `embr_autonomy/twin/web` dashboard, `viz/` other views, `checks/` evidence, `tests/`.

Measured in the cloud with a simulated 50 kg rover: a dry-day drive of 8-25 m succeeds 80% of the time (90% range 73-87), a steep one 70%, a wet one 61%
([report](docs/forecasts/quail_ridge_v1_drive_pods/report.md)). A whole search mission succeeds on 23 of 24 unseen worlds ([missions](docs/missions/README.md)).
All results and their limits: [docs/forecasts/](docs/forecasts/).

## Check the kit
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r embr_harness/python-requirements.txt
embr_harness/ci_check.sh      # validate gates/agents/skills + 45 harness and reference tests
```

## Install into the rover repo
```bash
python3 install_v5.py --repo ~/code/EMBR-AutoBot           # dry run
python3 install_v5.py --repo ~/code/EMBR-AutoBot --apply   # never overwrites
```
Repo-only files (`README.md`, `README_START_HERE.md`, `.gitignore`, `.github/`, `media/`, `docs/`) are not copied.

## Forecast the odds of each scenario
```bash
python -m embr_twin.forecast run    --out runs/forecast/qr1    # stop any time; the same command continues
python -m embr_twin.forecast report --out runs/forecast/qr1    # report.md and two figures
python -m embr_twin.rover.budget                               # mass, balance point, torque: ranges from the CAD
python -m embr_twin.rover.endurance                            # driving range per charge
```
The odds hold for the simulator and its assumed ranges, not for the real rover, which nobody has weighed yet.
To change something, edit a data file: parts and masses in `embr_twin/rover/budgets/`, scenarios in
`embr_twin/forecast/studies/`, places and data sources in `embr_twin/geo/` ([which open data, why, and how to swap it](embr_twin/geo/README.md)).
A trained policy is scored on the same rovers and places with `--policy path/to/model.zip`, then
`python -m embr_twin.forecast compare A B`.

## Train
`python -m embr_twin train --recipe proof` checks the chain, `--recipe quail_ridge` is the long run (not yet: see ROADMAP.md B4). Signs to watch and how to continue:
[training handoff](embr_harness/state/handoffs/2026-12-24_policy_training.md).

## CI
GitHub Actions (`.github/workflows/ci.yml`) runs on pull requests and pushes to main:
- **Kit checks** on Ubuntu: `embr_harness/ci_check.sh` and the twin tests.
- **Install into rover**: installs the kit into a fresh HEATRobotics/EMBR-AutoBot `main`
  checkout, fails if anything would be overwritten, then runs the harness checks and the
  upstream MuJoCo test suite there, then the `embr_twin` tests (terrain, rover, scene, env, API, PPO/SAC
  smoke training), a 20-episode baseline evaluation, physics traces, and renders the visuals,
  uploaded as a build artifact.

CI never runs Claude and never signs gates; gates are verified only by the loop on your Mac.
