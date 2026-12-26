# Paste this into Claude

Open Claude in `~/embr-qualridge-pr2` and paste:

```text
Read docs/claude_software_build_2026-12-26/00_START_HERE.md and INDEX.md, then follow the read order.
Then read HANDOFF.md, CLAUDE.md, embr_harness/CONSTITUTION.md,
embr_harness/state/NEXT_PROMPT_CONTEXT.md, ROADMAP.md and GOALS_STATUS.md.

The physical rover is expected in January. Do the software side now.

Current issues to fix, in this order:
1. Mission success can still include long obstacle contact. Seed 11 on this Mac
   succeeded with 30 s of contact. Make long contact a judged failure or a
   separate required result, and keep working the log-end wedge at seed 9810011.
2. Missions that run out of time on the way home. Start with ROADMAP A3b and
   the driver/mission handoff. Watch worlds 34, 37 and 41.
3. Poor GPS and GPS that stays wrong for minutes. Do not loosen the 1 m home rule.
4. Pine Trail still needs helps. The Mac dry run needed 3 helps in 1180 m.
   Keep rocks and logs consistent across legs if you change the corridor.
5. Draw Pine Trail in the live view. Add the missing dashboard pieces that do
   not need hardware: slope overlay, minimap, run download.
6. Write missing gate acceptance tests. Do not sign gates.
7. Training: run --recipe proof on this Mac. Watch planner exam draws 3 and 6.
   Do not start --recipe quail_ridge until a short trial beats the planner.

Rules:
- Follow the constitution. Controllers never read simulator truth.
- Change one thing at a time. Record experiments.
- Use unused seeds for any new claim. Spent ranges are in ROADMAP.md.
- One heavy job at a time on this Mac.
- Do not invent measurements. Unknown stays UNKNOWN.
- Do not push or merge.
- After each finished item, write a handoff and update NEXT_PROMPT_CONTEXT.md.

Start by running python -m embr_twin check, then take item 1.
```

## How to run agents

Use `10_AGENT_PLAYBOOK.md`. One chief owns the order. A specialist gets one packet and returns one handoff. Do not start five agents on the same planner file.
