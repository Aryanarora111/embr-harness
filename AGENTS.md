# For Cursor, Codex and other coding assistants

Read, in this order: `HANDOFF.md`, `CLAUDE.md` (the project rules; they apply to you too), `embr_harness/CONSTITUTION.md`,
`embr_harness/state/NEXT_PROMPT_CONTEXT.md`, `ROADMAP.md`. Load other documents only when
`embr_harness/knowledge/ROUTING_INDEX.md` points to them for your task.

- The sandbox, hooks and permission rules in `.claude/` do not protect you here, so follow them by hand: do not edit
  `embr_harness/spec/`, `embr_harness/harnesslib/`, `embr_harness/harness.py`, `.claude/settings.json` or `.claude/hooks/`; do not push,
  merge or force; do not lower a threshold, skip a test or call a gate verified.
- The rover simulator is a separate checkout (`../EMBR-AutoBot`) unless this kit was installed into it.
- `python -m embr_twin check` tells you in about 3 minutes whether the whole chain works. Run the tests that cover your change, then commit.
- `harness.py loop` starts the `claude` command and needs Claude Code; every other command works without it.
