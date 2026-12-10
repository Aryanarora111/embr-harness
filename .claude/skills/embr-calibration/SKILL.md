---
name: embr-calibration
description: Plan or analyse calibration of the twin against the physical EMBR rover (mass, inertia, motor/drivetrain, friction, thermal camera). Use for G_calibration_ready and any parameter whose status is ASSUMED or UNKNOWN.
when_to_use: Turning registry unknowns into measurements, or fitting parameters from logs.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/12_CALIBRATION.md`.
- Never command hardware from the harness. Produce test procedures the team runs and log formats they record.
- Each experiment: parameter(s), procedure, instrument and resolution, repetitions, expected range from the registry, acceptance tolerance, how the fit updates `embr_autonomy/twin/registry/parameters.json` (with provenance MEASURED, date, operator, file hash).
- Fit with held-out data; report residuals and uncertainty; keep the previous value in history.
