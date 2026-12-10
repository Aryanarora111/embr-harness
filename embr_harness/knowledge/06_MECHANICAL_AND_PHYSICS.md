# 06 — Mechanical and physics reference

Every number below is produced by `python3 embr_harness/reference/mechanics.py` (function `worked_examples`) from registry inputs. Re-run it after any registry change; do not edit numbers by hand.

## Units
All internal values SI. Conversion factors in `UNIT_TO_SI` (e.g. rpm → rad/s × 2π/60; g·cm² → kg·m² × 10⁻⁷; mN·m → N·m × 10⁻³). Unknown units raise an error instead of guessing.

## Rigid body
- Inertia must be symmetric, positive definite and satisfy the triangle inequality of principal moments (`inertia_valid`).
- Parallel axis: I_O = I_C + m(|d|²E − d dᵀ). Combination of parts: `combine` (total mass, COM, inertia about COM). Box: I = m/12·diag(sy²+sz², sx²+sz², sx²+sy²).

## Drivetrain envelope (ideal, steady state, no slip, no thermal derating)
Inputs: EC-i 52 420 W 24 V (nominal 0.972 N·m at 3800 rpm, stall 4.56 N·m, kt 0.0467 N·m/A), GPX 52 UP ratio 20700/988 ≈ 20.95, η = 0.92, gear limits 22.5 N·m continuous / 34.5 N·m intermittent, 4 motors, sprocket radius **proxy** = idler radius 0.0890 m (true sprocket radius UNKNOWN), current limit 30 A **assumed for the example only** (ESCON2 limit UNKNOWN).

| Quantity | Value |
|---|---|
| Output torque, continuous, per motor | 18.74 N·m (motor-limited; gear limit 22.5) |
| Output torque, peak, per motor | 27.00 N·m (30 A × kt × ratio × η) |
| Output speed at nominal | 18.99 rad/s |
| Track speed at nominal (proxy radius) | 1.69 m/s |
| Total continuous tractive force | 842 N |
| Total peak tractive force | 1214 N |
| Output power per motor at nominal point | 356 W |

**Finding:** 356 W exceeds the gearhead's 300 W continuous power rating, so the motor's nominal point cannot be used continuously through this gearhead; continuous operation is limited by gearhead power or thermal behaviour, not motor torque alone. At 1 m/s the power cap allows 4 × 300 W / 1 m/s = 1200 N, so the 842 N torque limit governs there.

## Grade capability (rigid slope, Coulomb friction, illustrative masses because true mass is UNKNOWN)
Motor-limited: largest θ with m g (sin θ + Crr cos θ) ≤ F, Crr = 0.05 (ASSUMED).
| Mass | 40 kg | 80 kg | 120 kg | 160 kg |
|---|---|---|---|---|
| Motor-limited grade | not limiting (F > m g) | not limiting | 42.8° | 29.5° |

Traction-limited: tan θ ≤ μ − Crr → 28.8° for μ = 0.6, 19.3° for μ = 0.4 (μ ASSUMED). For any plausible EMBR mass, traction (μ) limits climbing before motors do. Real slopes are not rigid planes: deformable soil, grousers and load transfer change this; the twin should measure it in simulation and then on the robot.

## Static rollover (rigid body, rigid plane; not a safe operating limit)
θ_tip = atan((half support − COM offset)/COM height). Half lateral support = 0.876/2 m (track separation), half longitudinal = 1.192/2 m (wheelbase), COM height ILLUSTRATIVE.
| COM height | 0.20 m | 0.30 m | 0.40 m |
|---|---|---|---|
| Lateral tip | 65.5° | 55.6° | 47.6° |
| Longitudinal tip | 71.5° | 63.3° | 56.1° |
Tip is not the binding limit on terrain the robot can climb by traction; dynamic effects (bumps, turning) lower it. Measure COM height (calibration C2).

## Skid steering (tracks)
Turning a tracked vehicle requires lateral track slip; required torque depends on the ratio of track contact length to separation (here ≈ 1.19/0.876 ≈ 1.36) and lateral friction. The twin's track approximation (idler cylinders) under-represents this; validate turn rate vs command against the robot (C4).

## MuJoCo contact parameters
- solref time constant ≥ 2 × timestep (timestep 0.001 s ⇒ ≥ 0.002 s; upstream uses 0.004 and 0.008).
- condim 3 (sliding friction) by default; condim 4/6 adds torsional/rolling friction, needed only if spin/rolling resistance matters.
- Pyramidal cone (upstream) vs elliptic: elliptic is more accurate for anisotropic friction, slower. Keep pyramidal unless a test shows a difference.
