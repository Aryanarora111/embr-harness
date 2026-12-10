# 08 — Sensors and MissionView (no oracle)

## Principle
Ground truth (exact pose, hotspot locations, terrain heights) feeds sensor *generation* only. Everything an autonomy component sees passes through `MissionView`, a frozen dataclass with timestamps, built from sensor outputs and declared operator inputs (goal, pre-mission map from the terrain artifact at its native resolution, mission bounds).

## Sensor models (DESIGN; parameters from registry, unknowns flagged)
| Sensor | Model | Known from source | Unknown → provisional |
|---|---|---|---|
| Thermal (Lepton 3.1R) | pinhole 160×120, HFOV 95° (≈ 1.658 rad), 8.7 Hz; radiometric temperature per pixel from scene temperature field rendered by MuJoCo camera + emissivity; noise NETD ≈ 50 mK; accuracy ±5 K or 5% (high gain); range −10 to 140 °C (high gain), up to 400 °C (low gain) with saturation | resolution, FOV, rate, ranges, accuracy | mount pose, emissivity of ground/ash, atmospheric attenuation |
| LiDAR | upstream `lidar.py` uses `mj_ray`; keep, add range noise, dropout, angular resolution | — | model, mount, rate |
| IMU | angular rate + specific force from MuJoCo sensors + bias random walk + white noise | — | model, noise densities |
| Encoders | wheel angle quantised to 4096 counts/rev (team documentation) | counts/rev | gear backlash effect (0.4° from GPX datasheet) |
| Position | GNSS-like: ENU position + 2–5 m noise (ASSUMED) at 1–10 Hz, optional outages | — | whether EMBR has GNSS |

## Tests (G_sensors)
- Oracle probe: run a controller with a MissionView whose sensors are disabled; it must not reach the goal better than chance (proves no hidden truth).
- Static analysis: `no_oracle_in_autonomy` forbid-regex over control/mission/rl.
- Thermal sanity: a known hot disc at a known distance yields the expected pixel footprint (from FOV geometry) and temperature within accuracy.
- Latency: each sensor stamps its sample time; MissionView never contains a sample newer than "now".
