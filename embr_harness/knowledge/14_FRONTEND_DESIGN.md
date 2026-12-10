# 14 — Frontend design spec: EMBR Mission Control

Stack: Vite + React + TypeScript + @react-three/fiber + drei + zustand; Playwright for e2e. (Latest on 2026-12-04: three 0.187, R3F 9.8, drei 10.7, React 19.3, Vite 8.4, TS 7.0, zustand 5.1, Playwright 1.65. Pin exact versions in package.json at G_frontend; check R3F/React compatibility then.) Viser (upstream dev viewer) stays for developers; the mission UI is the web app. Cesium is not used for the demo: a local ENU scene is simpler and keeps physics/visual parity; revisit only for city-scale context.

## Principles
1. **No fake values.** Every number comes from the API envelope; null → "—" with an UNKNOWN/UNAVAILABLE badge. ILLUSTRATIVE content is labelled in place.
2. **Truth is separated.** Debug ground-truth overlays are off by default, hatched, and labelled.
3. **Same frame as physics** (05). Terrain mesh built from the same heights file.
4. **Calm, legible, dense.** Engineering tool for a team, not a game.

## Layout (desktop ≥ 1280 px)
```
┌──────────────────────────────────────────────────────────────────────────────┐
│ EMBR Mission Control  [World ▾][Scenario ▾][Seed 42]  ● SIM  commit ab12cd  ⓘ │
├───────────────┬──────────────────────────────────────────────┬───────────────┤
│ MISSION       │                                              │ ROBOT         │
│ state SEARCH  │          3D VIEW (terrain, robot, path,      │ speed 0.82 m/s│
│ hotspots 2/—  │          hotspot tracks, lidar, fov cone)    │  SIM_STATE    │
│ time 04:12    │                                              │ pitch 6.1°    │
│               │   [cam: chase|top|free] [layers ▾]           │ battery —     │
│ CONTROL       │                                              │  UNKNOWN      │
│ (•)manual     │                                              │ motors (4)    │
│ ( )classical  │                                              │  τ, ω, I      │
│ ( )PPO  off*  ├──────────────────────────────────────────────┤ THERMAL       │
│ [ E-STOP ]    │ TIMELINE ▸ ||  ─────●───────── 04:12 / 10:00 │ [160×120 img] │
│               │ events: obstacle, intervention, detection     │ max 74.2 °C   │
├───────────────┴──────────────────────────────────────────────┴───────────────┤
│ Tabs: Live | Scenario Lab | Forecast (Monte Carlo) | Replay & Compare | Data │
│ footer: terrain HRDEM 1 m 20xx (OGL-Canada) · registry v3 (17 unknown)       │
└──────────────────────────────────────────────────────────────────────────────┘
* "off: gate G_ppo_flat not verified"
```
Scenario Lab: map view of the AOI with placeable obstacles/hotspots/low-traction polygons, distribution editor per parameter, validation messages, save as new version. Forecast: run campaign, progress, outcome bars with interval whiskers, conditioning sentence (11), paired comparison table. Replay: two episodes side by side, synced timeline, diverging-event markers. Data: registry table with provenance and calibration status; dataset licences.

Tablet (≥ 768 px): side panels collapse into drawers. Phone: read-only status and e-stop only.

## Design tokens
| Token | Light | Dark |
|---|---|---|
| `--bg` | #F6F7F9 | #0E1116 |
| `--panel` | #FFFFFF | #161B22 |
| `--text` | #1B1F24 | #E6EDF3 |
| `--muted` | #5B6573 | #8B97A6 |
| `--accent` (EMBR ember) | #D9480F | #FF7A3D |
| `--ok` / `--warn` / `--danger` | #2B8A3E / #B7791F / #C92A2A | #51CF66 / #FCC419 / #FF6B6B |
| `--truth-hatch` | #7048E8 | #9775FA |
Type: Inter (UI), JetBrains Mono (numbers, tabular figures). Spacing 4-px scale. Thermal palette: perceptually uniform (inferno), with legend in °C and the camera's accuracy band.

## Components
`ValueReadout` (value, unit, provenance badge, tooltip with source), `ProvenanceBadge`, `EStopButton` (always visible, keyboard Space, confirm-free), `ControlModeSelector` (disabled options show the gate reason), `TerrainMesh` (from heights file, LOD by tile), `RobotModel` (visual mesh, pose from stream), `ThermalView`, `TimelineScrubber`, `OutcomeChart` (interval whiskers), `ScenarioEditor`, `RegistryTable`, `LicenceFooter`.

## Performance
`frameloop="demand"` when paused; instanced meshes for repeated objects; < ~1000 draw calls; terrain as one mesh per tile; target 60 fps on the M2 at 1440p with one tile, ≥ 30 fps for the corridor.

## Acceptance (G_frontend)
Playwright: loads with backend, displays streamed values with badges, no numeric literal rendered without provenance (DOM scan of `[data-value]`), e-stop round-trip, disabled policy explains why, screenshots light/dark saved to evidence.
