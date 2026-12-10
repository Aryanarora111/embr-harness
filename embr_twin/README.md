# embr_twin: Quail Ridge terrain, training and visuals

Runs the **existing** EMBR rover simulator (`embr_local_sim`, from EMBR-AutoBot) on **real
terrain** and trains navigation policies on it. Nothing here replaces the upstream simulator.

| Module | Job | Depends on |
|---|---|---|
| `geo/` | AOI, Copernicus DEM → 10 m grid in EPSG:2955, 80 m patches | numpy (+ rasterio/pyproj to rebuild) |
| `rover/` | `RoverConfig` + `DrivetrainSpec`: motor torque, gear ratio, efficiency, mass as data | nothing |
| `sim/upstream_adapter.py` | the **only** file touching upstream internals (heightfield floor, param overrides) | embr_local_sim |
| `sim/terrain_sim.py` | rover + terrain patch, swappable without recompiling | geo, rover, adapter |
| `rl/` | Gymnasium env, classical baseline, PPO/SAC trainer, evaluator (Wilson CI) | sim |
| `viz/` | AOI map, MuJoCo renders + GIF, interactive Viser viewer | geo, sim |

## Setup (inside EMBR-AutoBot after `install_v5.py --apply`)
```bash
source .venv/bin/activate
pip install -e embr_autonomy/simulation/mujoco
pip install -r embr_twin/requirements.txt
python -m pytest -q embr_twin/tests          # 25 tests, ~1 min
```

## Use it
```bash
python -m embr_twin.viz.viser_view --overview                 # live 3D in the browser
python -m embr_twin.viz.render --out runs/visuals             # PNGs + drive.gif
python -m embr_twin.rl.evaluate --policy baseline --episodes 50
python -m embr_twin.rl.train --smoke                          # 1-minute pipeline check
caffeinate -i python -m embr_twin.rl.train --algo ppo --timesteps 1000000 --n-envs 8 --seed 0
python -m embr_twin.rl.evaluate --policy runs/rl/ppo_seed0/model.zip --episodes 50
```

### Swap the drivetrain
```bash
python -m embr_twin.rl.train --rover maxon_ec_i52_gpx52_21 --gear-ratio 35 --chassis-mass 45 ...
```
Or add a JSON file to `rover/presets/`. `upstream_default` changes nothing.

## What is real and what is not
- **Real:** terrain heights (Copernicus GLO-30, ~30 m, upsampled to 0.5 m), CAD rover geometry,
  Maxon datasheet numbers in the `maxon_ec_i52_gpx52_21` preset.
- **Not real yet:** the AOI waypoints are **estimated** (OSM/City GIS were blocked from the build
  machine); GLO-30 is a surface model (trees and roofs included) with no trail-scale detail;
  chassis mass (4 kg) and drive topology are provisional; training roughness is synthetic.
- Next data step on the Mac: digitise the route, fetch 1 m LidarBC DTM, rebuild with
  `python -m embr_twin.geo.build_dem` (or a LiDAR variant), re-run the tests.

Terrain attribution: contains Copernicus DEM GLO-30 data, © DLR e.V. 2010-2014 and © Airbus
Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.
