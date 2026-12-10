# V4 → V5 change report

| Area | V4 | V5 |
|---|---|---|
| Evidence | agent-writable `results.json` | HMAC-signed records from clean-worktree re-execution + independent verifier record; STALE on change |
| Gates | 26 prose gates | 32 executable gates (command, pytest, metrics, files, forbid/require regex), R0–R3 recovery first |
| Agents | referenced, missing | chief + researcher, scientist, builder, tester, verifier; validated; only chief delegates; no nesting |
| Skills / rules | referenced, missing | 9 skills, 3 path-scoped rules |
| Loop | 103-line runner | supervisor with lock, budgets, stream-json limit/auth detection, tamper check, commits, tags, signing, reports, exit codes |
| Safety | none shipped | settings.json: acceptEdits, bypass disabled, Seatbelt sandbox, deny list, network allow list; guard hook |
| Memory | NEXT_PROMPT_CONTEXT only | + task ledger, experiment memory, handoffs, decision/failure logs, SessionStart digest |
| Rover source | PR #13 `simulation/mujoco` | upstream main `embr_autonomy/simulation/mujoco`, PR audit with full SHAs and test results |
| Parameters | example registry | 62-parameter seed from CAD json, Maxon, GPX, PR 90, Lepton; unknowns null |
| Maths | prose | reference code + tests: terrain→hfield (raycast-verified), statistics (vs SciPy), mechanics; numbers in docs computed |
| Frontend | prose | wireframe, tokens, components, provenance envelope, acceptance |
| Requirements | none | CHAT_REQUIREMENTS, TRACEABILITY, PREVIOUS_DECISIONS, KNOWN_FAILURES, UNRESOLVED_QUESTIONS |
| Tests | evaluator self-test | 28 harness + 9 installer/schema + 8 reference tests (45) |
| Install | copy if absent | same no-overwrite principle + CLAUDE.md/settings merge guidance + .gitignore lines + self-check |
