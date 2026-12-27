# January prep, software only

The rover is expected in January. Software can make the first day useful. Software cannot fill measured fields.

## What to look at

| File | Why |
|---|---|
| `HANDOFF.md` section 6 | Measurement sheet, build, 90 s drive, fit |
| `embr_twin/rover/measurements/template.json` | Every value, estimate, unit, how to measure |
| `embr_twin/rover/measure.py` | `rover template` and `rover build` |
| `embr_twin/calibration/fit.py` | `--program`, `--weighed`, `--fit`, `--check` |
| `embr_twin/logs/format.py` | Parquet drive log, `source` simulation or robot |
| `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` | Q3 to Q8, Q11, Q13, Q14, Q17 to Q21 |
| `ROADMAP.md` section D | Physical steps |

## Leave measured fields null

`template.json` already has `measured: null` and CAD estimates. Keep them null until a person measures. `rover build` compares. `--write` saves a preset. Do not copy the p50 estimate into `measured`.

Weigh first: four scales, battery and probe included. The fit now requires `--weighed KG` and stops if the preset is more than 3% off. A wrong mass makes torque and drag look right and still be wrong.

## First-day software checklist

Prepare these before the rover arrives:

1. Empty measurement file from `python -m embr_twin rover template`.
2. Printed how-to from each `how` field in the template.
3. `python -m embr_twin.calibration.fit --program` output: four fit drives and two check drives.
4. Log folder that writes `embr_drive_v1` Parquet with `source: robot`, `slope_deg`, and `heading_deg`.
5. A one-page field sheet: mass, COM from four scales, wheel torque at the current limit, drive topology, e-stop behaviour, sensor list and mounts, GNSS 10 min stand under trees, ground clearance, low sensor or bumper.
6. A note that odds stay simulator odds until the fit says `trust: yes` on real logs.

## Questions the software must keep open

| Id | Ask | Why software cares |
|---|---|---|
| Q3 | Mass, COM, inertia | Physics and registry |
| Q4 | Which wheels are sprockets | Track model |
| Q5 | Current limits and control mode | Actuator model |
| Q6 | Lidar, IMU, GNSS and mounts | Sensors gate |
| Q7 | Probe rail or hinge, stroke | Mission sampling |
| Q11 | Battery capacity | Drain model, currently a range |
| Q13 | Wheel torque and turn rate | Weak-drive failures |
| Q14 | GNSS under trees, and how long an error lasts | Mission home |
| Q17 | Four separate motor speeds | Slope turning |
| Q18 | Does e-stop cut motor power | Slope hold |
| Q19 | Marker at the start | Helps lasting GPS error |
| Q20 | Clearance under the base plate | Belly on bumps |
| Q21 | Low sensor, bumper, rear view | Log-end wedge |

## Commands when the rover exists

```bash
python -m embr_twin rover template > embr_twin/rover/measurements/embr_01.json
# fill measured and uncertainty; leave the rest null
python -m embr_twin rover build embr_twin/rover/measurements/embr_01.json --name embr_01
python -m embr_twin rover build embr_twin/rover/measurements/embr_01.json --name embr_01 --write
python -m embr_twin.calibration.fit --program
python -m embr_twin.calibration.fit --rover embr_01 --weighed KG \
  --fit turns.parquet reversals.parquet turn_reversals.parquet curves.parquet \
  --check check_level.parquet check_slope.parquet
```

If the fit says `trust: no`, the simulated contact is wrong. That is ROADMAP A4. Do not retune friction to hide it.

## What software can finish before January

- Honest contact scoring
- Log-wedge detection and declared failure
- Return-home diagnosis
- GPS home proof without loosening 1 m
- Continuous corridor runner
- Live trail, slope, minimap, download
- Missing gate tests
- `--recipe proof` on this Mac
- Snow, late sensors, battery drain, labelled ASSUMED
- This measurement and log path, empty and ready

## What waits

- Real mass and COM
- Real torque
- Real GNSS logs
- Real clearance
- Real bumper decision
- Signed gates on the Mac loop
- Any claim that the physical rover drove Pine Trail
