---
name: embr-frontend-review
description: Build or review the EMBR mission-control frontend against the design spec (no fake values, provenance badges, frame parity, performance on M2). Use for G_frontend, G_manual_override, G_replay_compare, G_corridor_visual.
when_to_use: Any frontend change or UI review.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/14_FRONTEND_DESIGN.md` and `13_BACKEND_API.md`.
- Every displayed number comes from the backend state stream with a provenance field; missing values render as "—" with UNKNOWN/UNAVAILABLE badges. Grep for hardcoded numerals in components.
- Terrain mesh from the same terrain artifact as physics; check the frame parity landmarks.
- Performance: `frameloop="demand"` where idle, instanced repeated meshes, < ~1000 draw calls; measure FPS with Playwright on the M2.
- Run `npm run build`, `npm run test`, and the Playwright e2e for the gate. Attach screenshots in `embr_harness/evidence/<GATE>/`.
