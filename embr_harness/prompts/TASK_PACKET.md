# Task packet (copy, fill every field, register with `harness task new`)

- **id:** `<gate>-<short-slug>-<n>` (e.g. `G_terrain_patch-flipud-test-1`)
- **gate:** `<GATE_ID>`  **role:** researcher | scientist | builder | tester | verifier
- **objective (one line):**
- **why it matters / requirement ids:** (from `requirements/REQUIREMENTS_TRACEABILITY.md`)
- **context the specialist needs** (paste facts; they cannot see the chief's conversation):
- **inputs and their sources:** (file paths, registry ids, URLs with access dates)
- **allowed paths (may write):**
- **forbidden paths:** always `embr_harness/spec/**`, `embr_harness/harnesslib/**`, `embr_harness/harness.py`, `.claude/settings.json`, `.claude/hooks/**`, frozen tests
- **prior experiments to avoid repeating:** (from `harness exp check`)
- **acceptance criteria:** commands + thresholds, e.g. `harness check G_terrain_patch` passes; `pytest -q embr_autonomy/twin/tests/test_terrain.py` exit 0
- **budget:** minutes, max turns
- **stop conditions:** done | 3 failed attempts on one hypothesis | needs a path outside allowed | needs person input
- **handoff file:** `embr_harness/state/handoffs/<id>.md` (template: `HANDOFF_TEMPLATE.md`)
