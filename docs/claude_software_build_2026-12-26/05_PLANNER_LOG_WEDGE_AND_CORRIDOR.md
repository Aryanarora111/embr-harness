# Planner, log wedge, and corridor

## What to look at

| File | Why |
|---|---|
| `embr_twin/autonomy/planner.py` | Lidar memory, A*, stall, slip, detour |
| `embr_twin/autonomy/driver.py` | Exam driver and position tracking |
| `embr_twin/rl/safety.py` | Forward stop, tilt, reverse credit, probe lock |
| `embr_twin/control/pods.py` | Separate pod speeds on slopes |
| `embr_twin/eval/corridor.py` | Pine Trail legs and help count |
| `embr_twin/geo/paths.py` and `geo/routes/quail_ridge.json` | Mapped trail |
| `embr_twin/tests/test_corridor.py` | Corridor tests |
| `embr_harness/state/handoffs/2026-12-26_speed_and_tuning.md` | Why drives fail |
| `embr_harness/state/handoffs/2026-12-24_policy_training.md` | Exam places 3 and 6 |

## Planner facts

- Input is `MissionView` only.
- Obstacle grid cell 0.4 m. Body half-width 0.47 m.
- Default clearance 0.62 m. Max slope 27 deg, last resort above that.
- Stall: forward request, little odometry over about 3 s.
- Slip: wheels roll, GNSS stays.
- Recovery: back up, mark the stall point blocked, replan. Three recoveries near one spot start a detour.
- Reverse is blind. Safety allows autonomous reverse only over ground just driven, credit capped at 1.0 m.
- Shuttle turn exists and stays off (`shuttle_below` 0).

## Log wedge

Known picture from the driver handoff:

- Log radius about 12 cm. Lidar plane passes over it.
- Rover may reverse only 1 m of just-driven ground.
- Turning can slide it back onto the log.
- Four software exits failed.

Reproduction:

```bash
python -m embr_twin mission --seeds 1 --seed-base 9810011 --workers 1 --out runs/mission_9810011
```

Independent test seed: `9810011`. That range was used on 26 December. Use it to reproduce and diagnose. Do not reuse it for a new claim.

Watch:

- Does the lidar ever mark the log?
- Does contact start at the log end?
- Does recovery spend the reverse credit and stop with `rear_unseen`?
- Does the mission keep searching while contact continues?

Software exits worth one try each, then stop:

1. Treat long contact plus no progress as a stall even if the lidar is clear.
2. After that stall, refuse to keep searching until the rover is free or the mission declares failure.
3. If the person accepts a DESIGN bumper, add it as a labelled sensor and retest. Do not add it silently.

## Corridor

Current runner:

- One 80 m patch at a time.
- Legs of 28 m.
- Help = tip, or no 1 m of trail progress in 120 s.
- After a help, the rover is carried 3 m along the trail.
- Each leg redraws rocks and logs.
- Memory and filter restart. Position error is carried.

LOCAL-RUN dry day: 3 helps at 29 m, 248.5 m, 773.5 m. Four leaning legs, one of them 12.2 s.

A help count is useful. It is not yet a continuous trail twin.

Commands:

```bash
python -m embr_twin.eval.corridor --days 1 --jobs 1 --out runs/corridor_mac_dry
python -m embr_twin.eval.corridor --days 6 --scenarios nominal,slippery,poor_gps --out runs/corridor
```

One day on this Mac took about 7 minutes for the full 1180 m. Six days and three scenarios is the B9 hour-scale job. Run it alone.

## Exam places 3 and 6

The 88-drive exam is 8 places by 11 scenarios. Draws 3 and 6 are the weak places. Draw 3's gentle detour is about 85 m and does not fit the 150 s exam. `weak_drive` is 0 of 8 and is a torque requirement, Q13.

Before changing the planner for training:

1. Replay draws 3 and 6 with the planner.
2. Write whether each loss is slope, time, contact, or weak turn.
3. Only then change one planner setting.

## What good looks like

- Seed 9810011 is free or failed honestly.
- Corridor obstacles stay put across a leg boundary, or the report says they do not.
- A dry Mac corridor run is recorded with help places.
- Exam place notes exist before any new training trial.
