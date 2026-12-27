# Dashboard, world, and remaining software gaps

## What to look at

| File | Why |
|---|---|
| `embr_autonomy/twin/web/src/pages/Live.tsx` | Live layers. No Pine Trail layer today |
| `embr_autonomy/twin/web/src/pages/Lab.tsx` | Scenario Lab already loads `/api/trails/quail_ridge` |
| `embr_autonomy/twin/web/src/pages/Replay.tsx` | Exact replay exists. Operator download does not |
| `embr_twin/api/app.py` | `/api/trails/{site}` already exists |
| `embr_twin/api/session.py` | Live mission metrics, including contact |
| `embr_twin/api/recording.py` | Replay files under `runs/replays` |
| `embr_twin/geo/paths.py` and `geo/routes/quail_ridge.json` | Mapped trail in ENU |
| `embr_twin/geo/weather/quail_ridge.json` | Monthly wet share and snow-on-ground share |
| `embr_twin/rover/endurance.py` | Battery range already estimated |
| `embr_harness/requirements/GOALS_STATUS.md` | Dashboard gaps from the V4 screen list |
| `embr_autonomy/twin/tests/acceptance/test_G_frontend.py` | Browser tests to extend |

## Live layers today

`Live.tsx` offers:

- Planned route and goal
- Hot spots found
- Ground already seen
- Rover position estimate
- Lidar
- Thermal readings
- Trees, rocks and logs
- Contours and grid
- Collision shapes
- Ground truth (debug)

Scenario Lab draws Pine Trail and prints the OSM/Overture credit. Live does not. An operator watching a corridor or a Quail Ridge drive cannot see the mapped trail on the same ENU frame as the physics.

## Dashboard pieces GOALS_STATUS still lists as missing

From the V4 screen list:

1. Slope overlay
2. Risk overlay
3. Minimap
4. Robot camera
5. Download of a run as CSV or JSON
6. A slippery zone inside a patch
7. Continuous corridor in the dashboard

Robot camera stays unavailable until a camera exists. Put that in the UI as UNAVAILABLE. Do not fake a camera image from the god view.

Replay already stores `meta.json`, `episode.npz`, and world files. A download button can serve those files, or a CSV of the judged result. Keep provenance on every number.

## Frame rule

Live, Lab, Replay, and physics must share one ENU frame. `G_frame_parity` already checks that drawn poses match MuJoCo. A new trail layer must use the same transform as the rover pose. If the trail is offset, the operator will think the rover left the path when it did not.

## World gaps that do not need the rover

These are incomplete models. Label every new number ASSUMED or SOURCE.

### Snow

`geo/weather/quail_ridge.json` already has monthly `snow_on_ground_share`. January is 0.9527. Physics does not put snow on the ground. Winter odds stay too hopeful until a labelled snow layer exists: extra height or a friction change, with the basis written down.

### Battery

Mission budget is a time stand-in: `time_budget_s: float = 1500.0  # stands in for energy: no battery model exists`. `rover/endurance.py` already estimates range. Q11 is still 360 to 500 Wh. A drain model can use that range if labelled ASSUMED. Do not pick one capacity and call it measured.

### Late sensor readings

Late commands exist (`command_delay_s`). Late lidar, IMU, or GNSS readings do not. Add delay as a labelled scenario, then a test that a stale scan is unknown space.

### Soil

Ground is one friction value plus wet/slippery scenarios. Soil types beyond that are not built. A second labelled soil is software. Measured soil waits for January.

### Risk map and alternate routes

Forecast episodes already store places: `docs/forecasts/*/episodes.jsonl.gz`. A risk overlay can colour those places. Alternate route compare can score several `geo/paths.py` routes with the same forecast legs. Neither exists yet.

### Track contact

The simulated rover stands on chassis plate plus four idlers. Tracks are not the contact surface. A belt-shaped contact model can be built and labelled ASSUMED. Turn-grip numbers wait for a January log. ROADMAP A4.

## Three-room thermal and recorded frames

R2: three rooms of PR 88 run in the cloud. Missing: acceptance test and metrics. Room 3 is told where the spot is, so it is a guided test.

R6: sampled hotspots through the upstream thermal sensor, labelled synthetic. Adapter for recorded or live frames is not built. The adapter is software. Merging teammate PRs 84/88/90/92 is a team decision.

## What good looks like

- Live view draws Pine Trail with the same credit Lab already shows.
- Slope overlay and minimap exist and stay on the ENU frame.
- A finished run can be downloaded.
- Camera is marked unavailable.
- Browser tests cover the new layers.
- Snow, battery, and late sensors, if added, carry ASSUMED or SOURCE labels and do not change gate thresholds.

## Do not

- Draw the trail in a different frame from the rover.
- Invent a camera.
- Treat weather-file snow share as a measured snow depth on the trail.
- Merge teammate PRs.
