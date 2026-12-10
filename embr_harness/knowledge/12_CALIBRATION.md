# 12 — Calibration protocol (twin ↔ physical EMBR)

The harness never commands hardware. These are procedures the team runs; results enter the registry with provenance MEASURED.

| ID | Parameter(s) | Procedure | Instrument | Acceptance |
|---|---|---|---|---|
| C1 | total mass, per-track load | weigh whole robot; then each side on two scales | platform scales ±0.1 kg | 3 repeats within 0.5% |
| C2 | COM position/height | axle-load method level and tilted (≥ 15°) | scales + inclinometer | COM height ±1 cm |
| C3 | inertia (yaw) | bifilar/trifilar pendulum or spin-down with known torque | stopwatch / IMU | 3 repeats within 5% |
| C4 | drive response | step and ramp commands on blocks (tracks free) and on ground; log encoder speed, current | ESCON2 telemetry, encoders | fit motor+gear model; residual RMS < 10% |
| C5 | track–ground friction μ, rolling resistance | tilt-table or towed pull on representative surfaces (dirt, gravel, ash, grass) | force gauge | report distribution per surface |
| C6 | skid-steer turning | spin in place and fixed-radius turns at several commands | IMU yaw rate, video | turn rate vs command curve |
| C7 | thermal camera | blackbody or known hot plate at distances 1–5 m; emissivity of targets | Lepton + reference thermometer | temperature error within datasheet; footprint vs FOV model |
| C8 | sensor mounts | measure poses from CAD and by tape/photo | CAD + tape | ±5 mm, ±1° |

## Fitting (G_calibration_ready: the pipeline, tested on synthetic data)
1. Log format: CSV/Parquet with timestamps, commands, encoder, current, IMU; file hash recorded.
2. Fit parameters by least squares on training runs; validate on held-out runs; report residuals and parameter uncertainty.
3. Synthetic test: generate logs from the twin with known parameters + noise; the pipeline must recover them within tolerance. Only then use real logs.
4. Registry update keeps history; dependent gates become STALE automatically when the registry file changes (it is a gate input).
