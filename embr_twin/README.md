# embr_twin: Quail Ridge terrain, probabilistic worlds, training, API and visuals

Runs the **existing** EMBR rover simulator (`embr_local_sim`, from EMBR-AutoBot) on **real
terrain** in **uncertain worlds**, and trains and evaluates navigation on it. Nothing here
replaces the upstream simulator. Goal-by-goal status: `embr_harness/requirements/GOALS_STATUS.md`.

## Modules (one job each; swap any part without touching the others)
| Module | Job |
|---|---|
| `geo/` | AOI (estimated waypoints), two terrains: `cop30` (Copernicus, 10 m grid) and `hrdem1m` (NRCan 1 m bare-earth lidar), any-region import, 80 m patches |
| `rover/` | `RoverConfig` + `DrivetrainSpec`: motor torque, gear ratio, efficiency, chassis mass as data (presets) |
| `scene/` | Probabilistic world: priors (JSON) → sampled true terrain + trees, rocks, logs, hotspots, friction, sensor noise; MJCF |
| `sim/upstream_adapter.py` | the **only** file touching upstream internals (heightfield floor, objects, param overrides) |
| `sim/terrain_sim.py`, `sim/reset.py` | rover + true terrain + objects; contacts; patch swap; start placement on the wheels (pose writes only here) |
| `autonomy/` | sensor-only view, sensor-fault checks and the local planner (`--policy planner`) |
| `mission/` | search mission on sensors only: coverage lanes, thermal candidates, probe, target registry, return home |
| `eval/mission.py` | runs missions on held-out worlds and judges them against the hidden spots; nothing is fed back |
| `rl/` | Gymnasium env (sensor-only obs), pose estimator (odometry + GNSS), safety supervisor, baseline, hybrid, PPO/SAC trainer, evaluator |
| `logs/` | one Parquet format for simulated and real drives, and a recorder |
| `montecarlo.py` | N sampled worlds → success with 95% intervals, sensitivity by tercile, paired comparison |
| `checks/` | `rover_traces`, `r1_baseline`, `reset_audit`, `turning`, `dem_compare`: evidence scripts, one per question |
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
python -m pytest -q embr_twin/tests          # ~4 min
```

## Use it
```bash
python -m embr_twin.viz.viser_view --overview                 # live 3D; manual mode + e-stop in the panel
python -m embr_twin.api.server                                # http://127.0.0.1:8765/state
python -m embr_twin.viz.render --out runs/visuals             # PNGs + drive.gif
python -m embr_twin.checks.rover_traces                       # R1/R5 motion evidence
python -m embr_twin.montecarlo --policy baseline --episodes 200 --workers 7
python -m embr_twin.montecarlo --policy planner --rover maxon_limited_2nm --episodes 50   # the local planner
python -m embr_twin.eval.mission --seeds 12 --rover maxon_limited_2nm --out runs/missions   # full search missions, ~10 min
python -m embr_twin.rl.train --smoke                          # 1-minute pipeline check
python -m embr_twin.rl.pipeline --recipe quail_ridge            # teach, practise, examine, keep the best; stoppable
python -m embr_twin.montecarlo --policy runs/pipeline/quail_ridge/cycle0_seed0 --episodes 200 --out runs/mc_ppo
python -m embr_twin.montecarlo compare runs/montecarlo runs/mc_ppo   # paired, same worlds
python -m embr_twin.montecarlo --policy hybrid:runs/pipeline/quail_ridge/cycle0_seed0 --out runs/mc_hybrid
```
Options: `--rover maxon_ec_i52_gpx52_21 --gear-ratio 35 --motor-torque 1.2 --chassis-mass 45`,
`--prior none` (exact DEM, no objects). New region: `python -m embr_twin.geo.import_terrain --source cop30 --bbox LON0 LAT0 LON1 LAT1 --crs EPSG:xxxx --name my_area` (`--list` shows the sources; a new one is one JSON file in `geo/sources/`).

## Measured in the cloud (2026-12-22)
Held-out drives: 38/50 (was 27/50 on the same worlds). Held-out search missions: 8/12 with `maxon_limited_2nm`,
7/12 with `upstream_default`. Tables and commands: `embr_harness/state/handoffs/2026-12-22_audit_fixes.md`.

## Measured in the cloud, first version (2026-12-10, Linux, upstream_default rover)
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
Waypoints ESTIMATED; `cop30` is a 30 m surface model (EGM2008), not bare earth; `hrdem1m` is bare
earth but its vertical datum (CGVD2013) is source-reported, not checked; all scene priors
ASSUMED until measured; ground segmentation for the lidar is assumed perfect; GNSS canopy
degradation not modelled; GNSS noise is white, so averaging works better here than on a real
receiver; no full mission-control dashboard yet. See GOALS_STATUS.md.

`hrdem1m`: contains information licensed under the Open Government Licence - Canada (Natural
Resources Canada, HRDEM CanElevation Series, project BC-Okanagan_2018-1m).

Terrain attribution: contains Copernicus DEM GLO-30 data, © DLR e.V. 2010-2014 and © Airbus
Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.
