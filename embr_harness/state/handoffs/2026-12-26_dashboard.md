# Dashboard, risk map and route comparison (2026-12-26, cloud runs)

Work order item 6 and the display part of item 9 of `docs/claude_software_build_2026-12-26`.

## Built
- **Live view:** Pine Trail and the other mapped ways, placed through the terrain frame the physics uses (`web/src/lib/geo.ts`).
  A browser test compares the drawn points with map coordinates and terrain height. Slope and risk colouring of the ground with a legend, and a
  small map. New built-in scenario "Drive along Pine Trail".
- **Run download:** CSV, JSON or the whole recording as zip (`/api/replays/{id}/download`). Every column has its unit and where it comes from.
- **Robot camera:** shown as unavailable; the rover model has no camera and nothing is drawn in its place.
- **Risk by place:** stored forecast drives in 80 m squares. A square with fewer than 5 drives gets no number. Ranges are 90% and resample
  whole simulated days (`api/published.py`).
- **Other ways to Quail Ridge:** `geo/alternatives.py` finds them on the OpenStreetMap paths already imported. `forecast/routes.py` compares them.
  Results: `docs/forecasts/quail_ridge_routes_v1`.
- **Trail drive page:** plays back a whole trip with helps, obstacles, and where the rover believed it was (`api/corridor.py`).
  It reads `docs/corridor/*/days.jsonl.gz` and `runs/*/days.jsonl`. Fields: `eval/corridor.py`.

## Limits
- Risk and route odds hold for this simulator, assumed rover values and this controller version. They are not real-world odds.
- The routes come from OpenStreetMap. Nobody has walked the two alternatives for this project, and permission to drive there is not checked.
- The background of the close-up map is the lidar ground. The simulated ground differs from it by a sampled error.

## Not built
- A slippery zone inside a patch. MuJoCo gives one friction to the whole heightfield. A second heightfield geom over the zone, with its own
  friction, is the likely way (`sim/upstream_adapter.py`), with a test that a wheel crossing the edge feels no step.

## Check it
`python -m pytest -q embr_autonomy/twin/tests/acceptance/test_G_frontend.py embr_twin/tests/test_published.py embr_twin/tests/test_paths.py`
