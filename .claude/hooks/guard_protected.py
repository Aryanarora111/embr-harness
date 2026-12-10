#!/usr/bin/env python3
"""PreToolUse guard: blocks edits to protected harness files and dangerous shell commands.

Exit code 2 blocks the tool call and shows stderr to Claude (documented hook behaviour).
This is a guard-rail, not a sandbox: the bounded loop also hashes protected files and
halts on change, and signed verification needs a key agents cannot read.
"""
import fnmatch
import json
import re
import sys

PROTECTED = [
    "embr_harness/spec/gates.json", "embr_harness/spec/schemas/*", "embr_harness/spec/frozen_tests.lock.json",
    "embr_harness/harnesslib/*", "embr_harness/harness.py", "embr_harness/state/verified/*",
    ".claude/settings.json", ".claude/hooks/*",
]
DANGEROUS = [
    r"\bgit\s+push\b", r"\bgit\s+reset\s+--hard\b", r"\bgit\s+clean\s+-[a-z]*f", r"\bgit\s+checkout\s+--\s+\.",
    r"\bgit\s+branch\s+-D\b", r"\bgit\s+rebase\b", r"\bgit\s+filter-(branch|repo)\b", r"\brm\s+-[a-z]*r[a-z]*f?\s+(/|~|\$HOME|\.\s*$)",
    r"\bsudo\b", r"curl[^|]*\|\s*(ba)?sh", r"wget[^|]*\|\s*(ba)?sh", r"--dangerously-skip-permissions",
    r"bypassPermissions", r"\bgh\s+pr\s+(merge|create|comment|review)\b", r"\bchmod\s+-R\s+777\b",
    r"\.embr-harness", r"harness\.py\s+(--root\s+\S+\s+)?(verify|loop)\b", r"\bfreeze-tests\b.*--reason\s+['\"]?.{0,9}['\"]?\s*$",
]
WRITE_HINT = re.compile(r"(>|>>|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b|\btruncate\b|\bperl\s+-p?i|python3?\s+-c)")


def protected(path: str) -> bool:
    path = path.replace("\\", "/")
    return any(fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, "*/" + pat) for pat in PROTECTED)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool = event.get("tool_name", "")
    ti = event.get("tool_input", {}) or {}
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = ti.get("file_path") or ti.get("notebook_path") or ""
        if protected(path):
            print(f"BLOCKED: {path} is a protected harness/acceptance file. Do not edit it. If the contract is wrong, "
                  "write a proposal in embr_harness/state/proposals/ and tell the chief; a human changes it.", file=sys.stderr)
            return 2
    if tool == "Bash":
        cmd = ti.get("command", "")
        for pat in DANGEROUS:
            if re.search(pat, cmd):
                print(f"BLOCKED: command matches forbidden pattern {pat!r}. Use a safe alternative or ask the human.", file=sys.stderr)
                return 2
        if WRITE_HINT.search(cmd) and any(re.search(re.escape(p.split('*')[0]), cmd) for p in PROTECTED):
            print("BLOCKED: shell command appears to modify a protected harness file.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
