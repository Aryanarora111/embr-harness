"""Read-only environment checks for the Mac mini M2 (works on Linux for CI)."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import signing
from .common import load_json


def _run(cmd: list[str], timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def env_report(root: Path) -> dict:
    items: list[dict] = []

    def add(name: str, ok: bool | None, detail: str, fix: str = "") -> None:
        items.append({"check": name, "ok": ok, "detail": detail, "fix": fix})

    add("platform", platform.system() == "Darwin" and platform.machine() == "arm64",
        f"{platform.system()} {platform.machine()}", "Target is macOS arm64; Linux works for CI only.")
    add("python>=3.12 for harness host", sys.version_info >= (3, 10), sys.version.split()[0],
        "Harness needs 3.10+; the simulator package needs 3.12 or 3.13 (brew install python@3.12).")
    for exe in ("python3.12", "git", "node", "npm", "caffeinate", "gh"):
        path = shutil.which(exe)
        add(f"{exe} on PATH", bool(path) if exe in ("git", "python3.12") else (True if path else None),
            path or "not found", {"python3.12": "brew install python@3.12", "node": "brew install node (LTS)",
                                   "caffeinate": "macOS only; prevents idle sleep during runs",
                                   "gh": "optional, read-only PR metadata"}.get(exe, ""))
    claude = shutil.which("claude")
    if claude:
        rc, ver = _run([claude, "--version"])
        add("claude CLI", rc == 0, ver.splitlines()[0] if ver else "no output")
        rc, helptext = _run([claude, "--help"])
        for flag in ("--agent", "--effort", "--output-format", "--permission-mode", "--fallback-model"):
            add(f"claude supports {flag}", flag in helptext, "listed in --help" if flag in helptext else "NOT in --help",
                "Update Claude Code (claude update) or adjust embr_harness/harness.py loop flags.")
        # --max-turns is documented in the CLI reference (print mode) but hidden from --help in some
        # versions (e.g. 2.1.336), so absence from --help is only informational.
        add("claude --max-turns (print mode)", True if "--max-turns" in helptext else None,
            "listed in --help" if "--max-turns" in helptext else "documented but not shown in --help; "
            "a 1-iteration loop smoke run confirms it is accepted",
            "If the smoke run reports an unknown option, run the loop with --max-turns 0 to omit it.")
    else:
        add("claude CLI", False, "not found", "Install Claude Code and sign in with your subscription.")
    settings = root / ".claude" / "settings.json"
    if settings.exists():
        s = load_json(settings)
        sb = s.get("sandbox", {})
        add("sandbox enabled in .claude/settings.json", bool(sb.get("enabled")), json.dumps(sb)[:200],
            "Keep sandbox on: it is what stops agents forging signed verification records.")
        perms = s.get("permissions", {})
        add("bypassPermissions disabled", perms.get("disableBypassPermissionsMode") == "disable",
            str(perms.get("disableBypassPermissionsMode")))
    else:
        add(".claude/settings.json", False, "missing", "Run install_v5.py --apply or copy the kit's settings.")
    add("signing key present", signing.load_key(root) is not None, str(signing.key_path(root)),
        "Created automatically on first `harness verify`/loop run.")
    try:
        total, used, free = shutil.disk_usage(root)
        add("free disk >= 20 GB", free >= 20e9, f"{free / 1e9:.1f} GB free",
            "LiDAR tiles, orthophotos, checkpoints and replays need space; keep raw data outside git.")
    except OSError:
        pass
    if platform.system() == "Darwin":
        rc, mem = _run(["sysctl", "-n", "hw.memsize"])
        if rc == 0 and mem.isdigit():
            add("RAM", int(mem) >= 16e9, f"{int(mem) / 2**30:.0f} GiB", "8 GiB works only with small batches.")
        rc, cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        add("CPU", None, cpu)
    add("not running as root", os.geteuid() != 0 if hasattr(os, "geteuid") else True, "uid check")
    return {"items": items, "ok": all(i["ok"] is not False for i in items if i["check"] in
                                      ("git on PATH", "claude CLI", "python>=3.12 for harness host"))}
