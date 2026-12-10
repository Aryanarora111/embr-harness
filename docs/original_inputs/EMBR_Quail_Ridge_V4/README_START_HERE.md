# EMBR Quail Ridge | autonomous engineering kit v4
**Purpose:** one launch, one logical lead, fresh narrowly scoped workers, evidence-based delivery. This is an engineering specification and tested harness scaffold, NOT an implemented simulator, terrain dataset, CAD export or trained policy. Prepared 2026-12-03.

## Start on Apple Silicon macOS
1. In Terminal navigate to your existing Cursor EMBR repo. Run `git status`, inspect changes and make your own backup/commit of intentional work. Do not discard untracked CAD or checkpoints. Use a separate development checkout if needed.
2. Unzip this kit outside your repo. Run `python3 /path/to/EMBR_Quail_Ridge_V4/install_kit.py --repo "$PWD"` (dry-run). If the report looks right, repeat with `--apply`. Installer refuses differing existing files; review conflicts manually. The root CLAUDE.md is never silently replaced. For an existing CLAUDE.md add an explicit pointer to `embr_harness/CONSTITUTION.md` after reviewing it.
3. From repo root run `python3 embr_harness/loop.py --self-test` and `claude --version`. Run `claude --help` and confirm `--agent`, `--model`, `--effort`, and permission options match your installed version. Sign in with your intended Claude subscription; do not store API tokens in project files.
4. **Recommended first launch:** `claude --agent embr-lead --model opus --effort high "$(cat embr_harness/prompts/MASTER.md)"`. Select higher effort only if supported; Max is a subscription, not unlimited execution. Approve necessary safe project permissions or enable supported Auto mode after reviewing permissions. Review first tool calls before leaving.
5. **Optional bounded fresh-context loop:** `caffeinate -i python3 embr_harness/loop.py --minutes 120 --iterations 12 --mode auto --effort high` after checking local support and workspace trust. `--mode default` is safer but may need interaction or fail in print mode. Never use permission bypass on your main computer. The runner stops at limits, errors, repeated nonprogress or recorded completion. It does not renew usage limits. See `embr_harness/knowledge/01_AGENT_HARNESS.md`.
6. Final handoff: `embr_harness/state/NEXT_PROMPT_CONTEXT.md`, `state/results.json`, `runs/` and project README. No automatic push/merge. Do not expose hardware controls or publish CAD.

## Fresh project vs current work
Prefer current Cursor checkout + PR audit. New repository is acceptable if no work exists: use `git clone --branch autonomy/mujoco-baseline https://github.com/Thanmay30/EMBR-AutoBot.git` as reference; inspect actual current availability and choose a separate new branch. Do not clone over an existing checkout. The user wants an independent audit and coherent end-to-end build, not destruction of good work.

## Read map
- `embr_harness/prompts/MASTER.md`: single launch objective.
- `embr_harness/CONSTITUTION.md`: permanent principles.
- `embr_harness/knowledge/`: technical specs, source notes, detailed build requirements.
- `.claude/agents/`: executable Claude Code agent definitions, `.claude/skills/`: on-demand workflows.
- `embr_harness/spec/gates.json`: fixed acceptance/dependency contract; `state/results.json`: mutable verification records.
- `embr_harness/spec/`: parameter/telemetry/scenario/calibration schemas and seed policy.
- `embr_harness/loop.py`: bounded runner/checker, not a substitute for independent verification.

## Honest constraints
The public PR is available, but local Cursor files, exact manufacturing data, licensed raster tiles and physical hardware have not been inspected here. All numerical examples and recommended engineering thresholds are proposals, not measured specifications. Coverage and route bounds must be established from downloaded geographic data. Two hours is a work budget, not a guarantee of finishing the entire MVP or training competent policies.
