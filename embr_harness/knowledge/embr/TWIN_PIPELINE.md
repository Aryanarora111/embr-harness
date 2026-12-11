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
  adding motor torque (0.8-1.1x) and mass (0.9-1.25x) uncertainty: 23/60 (CI 0.27-0.51).
- `rl/safety.py` filters every command (env, API, viewer); `rl/hybrid.py` = learned + classical.
- `api/server.py` stdlib HTTP: /health /state /scene /terrain, POST /reset /mode /command /estop.
- `montecarlo.py` (Wilson, McNemar, Newcombe) and `checks/rover_traces.py` produce evidence.
- Upstream wheel loop is proportional-only: sags uphill, overspeeds downhill; weak turning.
- Status of every V4 gate and R0-R7: `embr_harness/requirements/GOALS_STATUS.md`.
  Next steps: `ROADMAP.md` at the repo root.
- Visual = physics check (`python -m embr_twin.checks.visual_physics`, also a test and a CI step):
  terrain mesh vs heightfield <1 cm, viewer geoms at MuJoCo poses, trunks buried on the downhill
  side, logs rest on their two highest supports (`_rest_line`), anchored rocks sunk by embedment +
  slope drop, loose rocks only below 10 deg true slope with rolling resistance 0.5 r and
  priority 2 (else smooth ellipsoids roll away). A parked rover slides where slope > atan(friction).
