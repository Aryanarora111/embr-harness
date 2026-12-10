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
