# EMBR V5 harness

Claude Code engineering harness for growing HEAT Robotics' existing MuJoCo rover simulator
(`embr_autonomy/simulation/mujoco` in HEATRobotics/EMBR-AutoBot) into a digital twin on real
Upper Cascades → Quail Ridge terrain. This repo holds the **kit**, not the twin: every product
gate starts UNKNOWN.

- **New machine or new Claude account? Start with [HANDOFF.md](HANDOFF.md).**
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
  - `api/` HTTP control (state, scene, manual/auto, e-stop), `viz/` matplotlib, MuJoCo and Viser views,
  - `checks/rover_traces.py` physics evidence, `tests/` (45 tests).

Measured in the cloud: classical baseline reaches 22/60 goals on sampled uncertain worlds
(95% CI 0.26-0.49; collision 0.21-0.44, stuck 0.57-0.80, unsafe tilt 0.00-0.09); 141 upstream rover tests pass. RL needs the long run on the Mac.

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

## Train on Quail Ridge (Mac mini M2)
```bash
pip install -r embr_twin/requirements.txt
python -m embr_twin.rl.train --smoke                                   # 1 minute
caffeinate -i python -m embr_twin.rl.train --algo ppo --timesteps 1000000 --n-envs 8
```
Drivetrain is swappable: `--rover maxon_ec_i52_gpx52_21 --gear-ratio 35 --motor-torque 1.2`.

## CI
GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:
- **Kit checks** on Ubuntu and macOS 15 (Apple silicon): `embr_harness/ci_check.sh` and the twin tests.
- **Install into rover**: installs the kit into a fresh HEATRobotics/EMBR-AutoBot `main`
  checkout, fails if anything would be overwritten, then runs the harness checks and the
  upstream MuJoCo test suite there, then the `embr_twin` tests (terrain, rover, scene, env, API, PPO/SAC
  smoke training), a 20-episode baseline evaluation, physics traces, and renders the visuals,
  uploaded as a build artifact.

CI never runs Claude and never signs gates; gates are verified only by the loop on your Mac.
