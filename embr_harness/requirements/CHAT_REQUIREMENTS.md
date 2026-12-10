# Requirements from the conversation

**Sources:** (B1) Aryan's brief "EMBR DIGITAL TWIN — DEEP RESEARCH, ARCHITECTURE AND AUTONOMOUS ENGINEERING HARNESS V5" and (B2) "EMBR — ADVANCED GOD AGENT RESEARCH AND AUTONOMOUS ENGINEERING SYSTEM", both 2026-12-04; (V4) the uploaded V4 kit; (RD) `EMBR_EXISTING_ROVER_PR_RECOVERY.md`. **The earlier chat transcript was not uploaded**, so requirements from earlier conversations are known only where V4 or RD restate them (marked V4/RD).

## Product (digital twin)
| ID | Requirement | Source |
|---|---|---|
| P1 | Reuse the existing EMBR rover simulator; never substitute a generic robot | B1, RD |
| P2 | Real terrain for Upper Cascades → Pine Trail → Quail Ridge via a reusable import pipeline for any region | B1, V4 |
| P3 | MuJoCo physics moves the robot; no teleporting/pose writes at runtime | B1, V4 |
| P4 | Physics and frontend share one terrain artifact and one frame | B1 |
| P5 | Sensors without oracle access; autonomy sees only sensor-derived data | B1 |
| P6 | Manual control, classical autonomy, PPO, SAC, hybrid; safety supervisor on all | B1, V4 |
| P7 | Hotspot search/sample mission with duplicate rejection and return home | V4 |
| P8 | Randomised, versioned, seeded scenarios (rockfall, logs, low traction, blocked trail, hotspots, custom) | B1, V4 |
| P9 | Monte Carlo with honest conditional probabilities and intervals | B1 |
| P10 | Calibration protocol and pipeline to the physical robot | B1 |
| P11 | God's-eye mission-control frontend; every displayed number from backend or labelled | B1 |
| P12 | Local backend/API contract | B1 |
| P13 | Manufacturing parameter registry with full provenance fields | B1 |
| P14 | Replay and paired controller comparison | V4 |
| P15 | Three-room thermal baseline (PR 88) and teammate PRs (84/90/92) preserved | RD |

## Harness and agents
| ID | Requirement | Source |
|---|---|---|
| H1 | Audit all V4 files: inventory, duplicates, contradictions, unsupported claims, weak verification, security risks, severity, blocking | B1 |
| H2 | Deep research with real sources; do not invent sources | B1, B2 |
| H3 | Chief ("God agent") + researcher, scientist, builder, tester, verifier; valid Claude Code configs | B2 |
| H4 | Bounded loop: time and iteration limits, usage-limit detection, recovery, git checkpoints | B1, B2 |
| H5 | Completion from objective evidence; never trust agent-written VERIFIED flags | B1 |
| H6 | Feature registry with dependencies and statuses UNKNOWN/NOT_STARTED/IN_PROGRESS/PARTIAL/FAILED/BLOCKED/VERIFIED; reopening | B1 |
| H7 | Experiment memory to avoid repeated failures | B2 |
| H8 | Layered Markdown knowledge with routing index; persistent knowledge ≠ model retraining | B1, B2 |
| H9 | Requirements files: CHAT_REQUIREMENTS, REQUIREMENTS_TRACEABILITY, PREVIOUS_DECISIONS, KNOWN_FAILURES, UNRESOLVED_QUESTIONS | B1 |
| H10 | Executable, tested scripts: installer, env check, repo audit, agent validation, gate validation, completion checker, loop, recovery, schemas, artifact registry, handoff templates, fixtures | B1 |
| H11 | Greenfield and continuation roadmaps; V4→V5 change report; known limitations; final independent review | B1 |
| H12 | Exact Mac mini M2 install and launch commands | B1 |
| H13 | No unrestricted permission bypass on the personal Mac; sandbox | B1 |
| H14 | Don't assume a subscription means unlimited execution | B1 |
| H15 | Don't claim the MuJoCo application is built when only the harness is prepared | B1 |
| H16 | Repos/PRs read-only; no pushes, PRs or machine changes without asking; don't overwrite V4 | coordinator relay of B1 constraints |
