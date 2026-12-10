# embr_twin: Quail Ridge terrain, probabilistic worlds, training, API and visuals

Runs the **existing** EMBR rover simulator (`embr_local_sim`, from EMBR-AutoBot) on **real
terrain** in **uncertain worlds**, and trains and evaluates navigation on it. Nothing here
replaces the upstream simulator. Goal-by-goal status: `embr_harness/requirements/GOALS_STATUS.md`.

## Modules (one job each; swap any part without touching the others)
| Module | Job |
|---|---|
| `geo/` | AOI (estimated waypoints), Copernicus DEM → 10 m EPSG:2955 grid, any-region import, 80 m patches |
| `rover/` | `RoverConfig` + `DrivetrainSpec`: motor torque, gear ratio, efficiency, chassis mass as data (presets) |
| `scene/` | Probabilistic world: priors (JSON) → sampled true terrain + trees, rocks, logs, hotspots, friction, sensor noise; MJCF |
| `sim/upstream_adapter.py` | the **only** file touching upstream internals (heightfield floor, objects, param overrides) |
| `sim/terrain_sim.py` | rover + true terrain + objects; contacts; patch swap |
| `rl/` | Gymnasium env (sensor-only obs), pose estimator (odometry + GNSS), safety supervisor, baseline, hybrid, PPO/SAC trainer, evaluator |
| `montecarlo.py` | N sampled worlds → success with 95% intervals, sensitivity by tercile, paired comparison |
| `checks/rover_traces.py` | forward/reverse/turn/brake, climb/descent/cross-slope, traction evidence (gates R1/R5) |
| `api/server.py` | local backend: state, scene, terrain, reset, manual mode, e-stop |
| `viz/` | AOI map, belief-vs-truth figure, MuJoCo renders + GIF, interactive Viser viewer |

## The world is uncertain on purpose
The rover is given the Copernicus DEM (**belief**). Each episode samples a **true** world from a
versioned prior (`scene/priors/quail_ridge_v0.json`): DEM + correlated height error (sigma
0.3-1.5 m, correlation 8-30 m) + micro-roughness; trees by a Poisson process thinned by aspect,
with DBH and height distributions; rocks by slope with a lognormal size distribution (small ones
near the path are free bodies with real mass, large ones anchored); logs, a 15% blocked-trail
log, ground friction 0.35-0.9, hotspots, sensor noise and GNSS error. Every parameter states its
basis and how to estimate it from data. Seeds make every run reproducible.

What the policy sees: goal vector from odometry + noisy GNSS, IMU attitude, gyro, odometry speed,
the belief heightmap and a 21-ray lidar (ground segmented out). Never the truth.

## Setup (inside EMBR-AutoBot after `install_v5.py --apply`)
```bash
source .venv/bin/activate
pip install -e embr_autonomy/simulation/mujoco
pip install -r embr_twin/requirements.txt
python -m pytest -q embr_twin/tests          # 45 tests, ~1-2 min
```

## Use it
```bash
python -m embr_twin.viz.viser_view --overview                 # live 3D; manual mode + e-stop in the panel
python -m embr_twin.api.server                                # http://127.0.0.1:8765/state
python -m embr_twin.viz.render --out runs/visuals             # PNGs + drive.gif
python -m embr_twin.checks.rover_traces                       # R1/R5 motion evidence
python -m embr_twin.montecarlo --policy baseline --episodes 200 --workers 7
python -m embr_twin.rl.train --smoke                          # 1-minute pipeline check
caffeinate -i python -m embr_twin.rl.train --algo ppo --timesteps 1000000 --n-envs 8 --seed 0
python -m embr_twin.montecarlo --policy runs/rl/ppo_seed0/model.zip --episodes 200 --out runs/mc_ppo
python -m embr_twin.montecarlo compare runs/montecarlo runs/mc_ppo   # paired, same worlds
python -m embr_twin.montecarlo --policy hybrid:runs/rl/ppo_seed0/model.zip --out runs/mc_hybrid
```
Options: `--rover maxon_ec_i52_gpx52_21 --gear-ratio 35 --motor-torque 1.2 --chassis-mass 45`,
`--prior none` (exact DEM, no objects). New region: `python -m embr_twin.geo.build_dem --bbox LON0 LAT0 LON1 LAT1 --crs EPSG:xxxx --name my_area --out embr_twin/data/my_area.npz`.

## Measured in the cloud (2026-12-10, Linux, upstream_default rover)
- Baseline on 60 sampled worlds (terrain, objects, friction, sensor noise, motor torque and mass):
  22/60 success (95% CI 0.26-0.49). Conditional event rates (95% Wilson): collision 19/60
  (0.21-0.44), stuck at some point 42/60 (0.57-0.80), unsafe tilt 1/60 (0.00-0.09), tipped 0/60.
  Successful runs: travel time median 56 s (p10-p90 33-120 s), path length median 17 m.
  These are conditional on the uncalibrated model and controller, not real-world odds.
- Without motor/mass uncertainty the same baseline reached 31/60 (0.39-0.64); steeper patches, longer goals
  and rocky ground lower success; 0/11 on blocked-trail worlds in an earlier run.
- Odometry alone drifted several metres per minute on slopes; GNSS fusion fixed most of that.
- Upstream wheel loop is proportional-only: it sags uphill (0.19 m/s of 0.35 commanded on 10 deg)
  and overspeeds downhill (0.48 m/s). Turning in place reaches ~0.2 rad/s of 1.25 commanded.
- Maxon preset on the provisional 4 kg chassis is unrealistic; weigh the rover.

## Assumptions and gaps
Waypoints ESTIMATED; GLO-30 is a 30 m surface model (EGM2008), not bare earth; all scene priors
ASSUMED until measured; ground segmentation for the lidar is assumed perfect; GNSS canopy
degradation not modelled; mission (3 hotspots, duplicate rejection, return home) not wired on
terrain; no full mission-control dashboard yet. See GOALS_STATUS.md.

Terrain attribution: contains Copernicus DEM GLO-30 data, © DLR e.V. 2010-2014 and © Airbus
Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.
