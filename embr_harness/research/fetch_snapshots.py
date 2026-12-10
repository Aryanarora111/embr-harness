"""Download offline copies of the reference docs the harness cites (not committed: third-party text).

    python3 embr_harness/research/fetch_snapshots.py

Writes embr_harness/research/snapshots/ (git-ignored). Re-run before relying on a detail;
the docs change.
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "snapshots"
CC = "https://code.claude.com/docs/en/{}.md"
PAGES = {
    f"cc_{p}.md": CC.format(p)
    for p in ["agent-teams", "checkpointing", "cli-reference", "common-workflows", "costs", "headless", "hooks",
              "memory", "model-config", "permissions", "sandboxing", "settings-reference", "settings", "skills",
              "sub-agents"]
}
PAGES["mj_xml.rst"] = "https://raw.githubusercontent.com/google-deepmind/mujoco/main/doc/XMLreference.rst"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    failed = 0
    for name, url in PAGES.items():
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                (OUT / name).write_bytes(r.read())
            print(f"ok   {name}")
        except Exception as exc:  # keep going; report at the end
            failed += 1
            print(f"FAIL {name}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
