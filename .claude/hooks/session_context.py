#!/usr/bin/env python3
"""SessionStart hook (startup|resume|compact): print a compact state digest.

Stdout of a SessionStart hook is added to Claude's context, so after compaction the
session re-anchors on durable state instead of a lossy summary.
"""
import json
import subprocess
import sys
from pathlib import Path

root = Path.cwd()
out = ["[EMBR harness digest — durable state, re-read before acting]"]
try:
    st = subprocess.run([sys.executable, "embr_harness/harness.py", "status", "--brief"], cwd=root,
                        capture_output=True, text=True, timeout=60)
    lines = st.stdout.strip().splitlines()
    out += lines[:25] if lines else ["(no gate has evidence yet)"]
except Exception as exc:  # never block a session because of the digest
    out.append(f"(status unavailable: {exc})")
nxt = root / "embr_harness/state/NEXT_PROMPT_CONTEXT.md"
if nxt.exists():
    out.append("--- NEXT_PROMPT_CONTEXT.md (head) ---")
    out += nxt.read_text().splitlines()[:30]
out.append("Rules: CLAUDE.md + embr_harness/CONSTITUTION.md. Route reading via embr_harness/knowledge/ROUTING_INDEX.md.")
print("\n".join(out))
