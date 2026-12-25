# embr_twin pipeline (added 2026-12-10)

Code: `embr_twin/` (see its README). Read before touching terrain, training or visuals.

- Terrain: Copernicus GLO-30 DSM, tile N49 W120, reprojected to EPSG:2955 at 10 m,
  committed as `embr_twin/data/quail_ridge_cop30.npz` with a hashed manifest. AOI waypoints
  are ESTIMATED (G_geo_aoi still open). DSM, EGM2008 heights, no trail-scale detail.
- Physics: upstream `Simulator` with its floor plane swapped for a heightfield by
  `embr_twin/sim/upstream_adapter.py` (the only upstream coupling). Heightfield geom sits at
  z = -40 m with an 80 m fixed range so patches swap without recompiling (MuJoCo does not
  refresh static geom poses). Texture row 0 = north on the heightfield (render-tested).
- Rover parts are data: `RoverConfig`/`DrivetrainSpec`, presets in `embr_twin/rover/presets`.
  CAD body re-applies its bundled torque/mass, so overrides go through `param_overrides`.
- RL: Gymnasium env (80 m patch, goal 8-25 m, 0.2 s actions), heading-controller baseline,
  SB3 PPO/SAC. Eval seeds start at 1,000,000. Report with Wilson CIs on roughness 0.
- Measured 2026-12-10 (Linux cloud): baseline 9/10 goals with upstream_default; Maxon preset on
  the 4 kg chassis only 3/10 (implausible mass + 18.7 N*m wheels): weigh the rover first.
- Linux: loading OSMesa (MUJOCO_GL=osmesa) in the same process as torch segfaults. Render in a
  separate process.

## Additions (2026-12-10, later)
- World is probabilistic: `embr_twin/scene/priors/quail_ridge_v0.json` (versioned, seeded) samples
  terrain error (belief vs truth), trees (collision trunks, visual canopy), rocks (small = free
  bodies, large = anchored), logs, blocked trail, ground friction, hotspots and sensor noise.
  Every parameter has `dist`, `basis` and `estimate_by`. The rover only sees the belief map.
- Floor geom has `priority="1"` (ground friction wins in contacts) and `group="2"` (2D lidar
  ignores the ground: assumed perfect ground segmentation).
- Observations are sensor-only: odometry + gyro fused with a 1 Hz GNSS fix
  (`rl/estimator.py`); without GNSS the baseline fell to 8/60, with it 31/60 (CI 0.39-0.64);
  adding motor torque (0.8-1.1x) and mass (0.9-1.25x) uncertainty: 22/60 (CI 0.26-0.49).
- `rl/safety.py` filters every command (env, API, viewer); `rl/hybrid.py` = learned + classical.
- `api/server.py` stdlib HTTP: /health /state /scene /terrain, POST /reset /mode /command /estop.
- `montecarlo.py` (Wilson, McNemar, Newcombe) and `checks/rover_traces.py` produce evidence.
- Upstream wheel loop is proportional-only: sags uphill, overspeeds downhill; weak turning.

## Additions (2026-12-22, audit fixes)
- Terrain `hrdem1m`: NRCan HRDEM 2018 lidar DTM, 1 m, cropped to the AOI (`geo/import_terrain.py`). Against it
  the Copernicus surface is off by 0.55 m RMS (median patch, plane removed) and hides steepness: the median
  steepest slope of a patch is 18.6 deg in the lidar and 7.4 deg in Copernicus (`checks/dem_compare.py`).
- Priors are versioned: v0 unchanged; `quail_ridge_v1` fixes object support; `quail_ridge_dtm_v1` = v1 on `hrdem1m`.
- One command path (`autonomy/`, `rl/safety.py`): sensor faults latch, probe out means no driving, e-stop latches.
- Starts: `sim/reset.py` sets the rover on its wheels, then lets it settle, or reports `invalid_start`
  (counted as a failure in Monte Carlo, never hidden).
- Wheel slip is mostly invisible to these sensors. The estimator trusts GNSS more and turning less; a remembered
  spot can still be about 2 m off, so the mission acts on a recent thermal look.
- Turn rate on flat ground is about 0.2 rad/s whatever the torque (`checks/turning.py`): lateral scrub, not motor power.
- Dev seeds: 3,000,000+ (drives), 3,100,000+ (missions). Held-out: 5,000,000+ and 6,000,000+, used on 2026-12-22;
  take a new range for the next claim.

## Additions (2026-12-24, forecasts)
- Rover estimate: `rover/budget.py` adds up the parts found in the CAD (`rover/budgets/embr_cad_v1.json`), each with a
  range and its basis. One draw is one consistent rover (mass, COM, inertia, torque, battery). Middle: about 50 kg.
  Preset `embr_estimated`, or `rover="budget:embr_cad_v1"` on the training branch. Nothing has been weighed.
- `sim/upstream_adapter.py` `rover_body(...)`: real COM and inertia, springs scaled to the mass, wheel drag, elliptic
  friction cone. Without the last two a parked rover crept 4-5 cm/s on slopes. Old presets keep upstream's body.
- Forecast (`forecast/`): `study` (what is unknown) -> `runner` (resumable, refuses to mix code versions) -> `tasks`
  (the only part that knows the simulator) -> `analysis` (statistics only) -> `report`.
  Two numbers per scenario: the average over plausible rovers, and the wider range for the one real rover.
- World: prior `quail_ridge_corridor_v2` with trees and buildings from the 2018 lidar (`geo/canopy.py`). Quail Ridge is
  north-northwest of campus; the old waypoint in the fields to the east was wrong.
- Forecast seeds are 9,100,000+. Resume note: `embr_harness/state/handoffs/2026-12-24_forecast.md`.
- Status of every V4 gate and R0-R7: `embr_harness/requirements/GOALS_STATUS.md`.
  Next steps: `ROADMAP.md` at the repo root.
