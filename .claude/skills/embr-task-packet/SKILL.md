---
name: embr-task-packet
description: Write and register a task packet for one EMBR specialist (researcher, scientist, builder, tester, verifier). Use before delegating any EMBR work.
when_to_use: The chief is about to delegate work or split a gate into tasks.
allowed-tools: Read, Bash, Write
---
1. Pick one gate and one objective that a single specialist can finish in ≤ 60 minutes.
2. Copy `embr_harness/prompts/TASK_PACKET.md` and fill every field: id, gate, role, objective, context (paste the facts; the specialist cannot see your conversation), allowed paths, forbidden paths, inputs with sources, acceptance criteria (commands + thresholds), budget, stop conditions, handoff path.
3. Register it: `python3 embr_harness/harness.py task new --id <id> --gate <G> --role <role> --objective "<one line>" --allow <path>... --accept "<criterion>"... --budget <min>`. A duplicate objective is refused: reuse or reopen the existing task instead.
4. Check prior experiments: `harness exp check --area <area>`. Put relevant failures in the packet so they are not repeated.
5. Delegate with the Agent tool, passing the full packet text.
