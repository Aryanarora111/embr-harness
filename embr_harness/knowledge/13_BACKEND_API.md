# 13 — Backend and API contract (local only)

FastAPI + uvicorn bound to `127.0.0.1` (never 0.0.0.0 on the personal Mac). Pydantic v2 models are the contract; the OpenAPI schema is exported to `embr_autonomy/twin/web/src/api/schema.json` and the frontend types are generated from it, so the two cannot drift silently.

## Value envelope (every number the UI may show)
```json
{"value": 1.42, "unit": "m/s", "provenance": "SIM_STATE|SENSOR|MEASURED|SOURCE|COMPUTED|ILLUSTRATIVE|UNKNOWN|UNAVAILABLE",
 "source": "sim.robot.speed_est | registry:motor.nominal_torque | run:<id>", "t": 12.345}
```
`value` is `null` for UNKNOWN/UNAVAILABLE. The UI renders the badge from `provenance`.

## REST
| Method & path | Purpose |
|---|---|
| GET `/api/health` | versions (commit, mujoco, registry hash, terrain id) |
| GET `/api/worlds`, `/api/terrain/{id}/manifest`, `/api/terrain/{id}/heights` | terrain artifact (same file physics uses; binary float32, north-up, with grid/frame in manifest) |
| GET `/api/registry` | parameters with provenance |
| GET/POST `/api/scenarios`, GET `/api/scenarios/{id}` | list/create versioned scenarios (validated) |
| POST `/api/sessions` `{world, scenario, seed, controller}` → `{session_id}` | start a simulation session |
| POST `/api/sessions/{id}/control` `{mode: manual|classical|ppo|sac|hybrid, ...}` | switch command source (refused if the policy's gate is not VERIFIED) |
| POST `/api/sessions/{id}/estop`, `/reset_estop` | latch / explicit reset |
| POST `/api/campaigns` `{scenario, n, controllers[], seeds}` → job id | Monte Carlo campaign via job runner |
| GET `/api/campaigns/{id}` | progress, k/N, intervals, conditioning text |
| GET `/api/replays/{id}` | recorded episode for exact replay |

## WebSocket `/ws/sessions/{id}`
Server → client at 30 Hz (configurable): `{"t", "robot": {"pos_enu", "quat_wxyz", "vel_body"}, "tracks": {...}, "sensors": {"thermal_frame_ref", "lidar_ref"}, "mission": {"state", "hotspots_found"}, "supervisor": {"estop", "interventions"}, "values": {name: envelope}}`. Debug truth overlays are a separate channel `debug_truth` that the UI labels "GROUND TRUTH (debug)".
Client → server: `{"type": "teleop", "left": -1..1, "right": -1..1, "seq"}` (supervisor applies limits and the 0.5 s timeout), `{"type": "pause"|"resume"|"step"}`.

## Tests (G_api)
Schema snapshot test; WebSocket contract test with a fake client; e-stop latency < 100 ms wall-clock; refusing a non-verified policy; every numeric field carries provenance (recursive schema walk).
