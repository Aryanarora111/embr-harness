# 01 — Agent architecture: research and decision

## Question
How should Claude Code be organised so that long, unattended EMBR work makes real progress without false completion claims, runaway cost, or damage to the Mac and repositories?

## What the evidence says (sources in research/SOURCES.md)
- **Long-running harness work (Anthropic, Nov 2025; Mar 2026):** progress comes from an external, structured feature list, a progress file read at each session start, incremental commits, and an evaluator separate from the generator. The main failure is *premature victory*: the agent declares done. Evaluators are lenient unless their contract defaults to FAIL and they cannot edit code.
- **Multi-agent systems (Anthropic, Jun 2025; Cognition, Jun 2025):** parallel sub-agents help breadth research (~90% better on research evals) but cost ~15× chat tokens, and tightly coupled coding suffers when context is split. Parallel writers on shared code conflict.
- **Ralph loops (Huntley, 2025):** a bash loop re-running one prompt works for greenfield churn, but has no notion of evidence, cost, or stopping; evidence is anecdotal.
- **Claude Code mechanics (docs, 2026-12-04):** sub-agents get a fresh context, their own tools, model, effort, permission mode and turn limit. `tools: Agent(a, b)` restricts which types the main agent may spawn. Sub-agents can nest up to 3 levels by default; `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` disables nesting. Agent teams are experimental and multiply token use. Hooks can block tool calls (exit 2) and inject context at SessionStart.

## Decision (DESIGN, adopted for V5)
1. **One chief, five specialists, no teams.** `embr-chief` runs as the main thread (`claude --agent embr-chief`), plans, delegates and integrates. Specialists: researcher (web, no shell), scientist (maths/provenance), builder (code in allowed paths), tester (tests only), verifier (read-only + shell, writes one record). Agent teams are not used: cost and coordination overhead without a clear gain for coupled code.
2. **Curator is a chief responsibility**, not a seventh agent: curating knowledge needs the integration context the chief already holds.
3. **No nesting.** Only the chief has the Agent tool; settings set spawn depth 1. Max 2 specialists in parallel on the M2, never two builders on overlapping paths.
4. **Evidence is external to the agents.** Gates live in a protected spec; status is computed by the harness; VERIFIED requires (a) checks re-executed in a clean worktree at a commit, (b) an independent verifier record from a different task/session, (c) an HMAC signature by a key only the loop process can read. The chief nominates; it cannot sign.
5. **The loop is a supervisor, not an agent.** A Python process enforces wall-clock and iteration budgets, detects usage limits and auth failures from stream-json, commits and tags checkpoints, checks protected files for tampering, signs nominated gates, and stops on no-progress.
6. **Model/effort defaults:** chief, scientist, builder, verifier on `opus`/high; researcher, tester on `sonnet`. Loop uses `--fallback-model sonnet`. These are cost choices; change them in the agent files.

## Why not other options
| Option | Rejected because |
|---|---|
| Single agent, no verifier | Premature victory is the documented failure; self-grading is lenient |
| Agent teams / swarm | Experimental; token cost multiplies; shared-code conflicts |
| Ralph loop only | No evidence model, no stop condition beyond time |
| Agent-written VERIFIED flags (V4) | Any agent can write the JSON; a hash proves only that a file exists |
| `bypassPermissions` for unattended runs | The brief forbids it on the personal Mac; sandbox + allow-list gives autonomy without it |

## Known limits of the design
- Tamper resistance relies on the sandbox denying reads of `~/.embr-harness`. If the person disables the sandbox, an agent could read the key. The loop also detects protected-file edits after each iteration, but cannot detect a key read.
- The verifier is the same model family as the builder; independence is of context, not of judgement. Gates with mechanical checks carry most of the weight.
- Subscription usage limits are not knowable in advance; the loop stops cleanly on a limit signal and does not retry in a tight loop.
