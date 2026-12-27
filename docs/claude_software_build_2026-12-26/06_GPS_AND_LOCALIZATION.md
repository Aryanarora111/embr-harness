# GPS and localization

## What to look at

| File | Why |
|---|---|
| `embr_twin/mission/localizer.py` | Joint filter, lasting error, repeat looks |
| `embr_twin/mission/ground.py` | Terrain-aided home recognition |
| `embr_twin/sensors/gnss.py` | GNSS model |
| `embr_twin/rl/estimator.py` | Drive estimator |
| `embr_twin/forecast/studies/quail_ridge_gps_v1.json` | GPS study draws |
| `embr_twin/mission/executive.py` | Home claim and witness |
| `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` Q14, Q19 | Receiver and marker |
| `embr_harness/state/handoffs/2026-12-26_driver_and_mission.md` | Latest GPS results |

## What is already built

- Drive estimator fuses signed odometry, gyro, and GNSS.
- Mission localizer holds a lasting GPS bias as its own unknown.
- Ground slope around home is remembered after a 4 m departure.
- A look counts only for what is new in it (`REPEATS`).
- Home needs witness fixes. The rover stops after the declared home rounds and reports that it cannot prove home.

## Latest HISTORICAL scores

Last unused-world test in the driver handoff:

| Scenario | Success | False home claims |
|---|---|---|
| Normal GPS | 14 of 15 | 0 of 14 |
| Poor GPS | 13 of 15 | 0 of 13 |
| GPS wrong for minutes | 8 of 20 | 0 of 9 |

The older whole-mission forecast `quail_ridge_missions_v1` still says poor GPS 5 of 30. That forecast is older code. Do not mix the two tables.

## Failure kinds

1. **Out of time on the way home.** Driving problem. See file 04 and 05.
2. **Home, cannot prove it.** Lasting GPS error. More remembered ground around home is the current idea: longer departure or a crossing departure.
3. **False home.** Must stay at zero. The last fix made the rover more willing to say it cannot prove home.
4. **Filter too sure.** The handoff recorded up to 8 m of error at a reported 0.9 m while GPS stayed wrong. Check this before trusting sigma.

## Seed rules

- Tune on `quail_ridge_gps_v1` draws 0 to 11.
- Draws 30 to 104 are spent.
- Draws 105 and up are free for a new claim.
- One mission per draw for a claim. Do not retune on the claim draws.

## Research that is allowed

Bounded question: does a crossing departure reduce "home but cannot prove it" without raising false claims?

Read the current `ground.py` and the Wheel-SLAM note already cited in the driver handoff. Do not start a literature survey. Two sources, then a trial on development draws.

## January measurement

Q14: ten minutes standing under trees, one GNSS fix a second, and a note of how long an error lasts. Until that log exists, lasting-error ranges stay ASSUMED.

## What good looks like

- Lasting-error success above 8 of 20 on unused draws.
- No false home claim.
- Sigma is not far below the true error on the claim traces.
- Home radius stays 1 m.
