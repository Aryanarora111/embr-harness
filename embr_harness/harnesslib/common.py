"""Shared helpers for the EMBR harness. Standard library only (Python >= 3.10)."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable

HARNESS_VERSION = "5.0.0"

# Paths relative to the repository root.
HARNESS_DIR = Path("embr_harness")
SPEC_GATES = HARNESS_DIR / "spec" / "gates.json"
FROZEN_TESTS = HARNESS_DIR / "spec" / "frozen_tests.lock.json"
STATE_DIR = HARNESS_DIR / "state"
TASKS_FILE = STATE_DIR / "tasks.json"
EXPERIMENTS_FILE = STATE_DIR / "experiments.jsonl"
NOMINATIONS_FILE = STATE_DIR / "nominations.json"
VERIFICATIONS_DIR = STATE_DIR / "verifications"
STOP_FILE = STATE_DIR / "STOP"
RUNS_DIR = HARNESS_DIR / "runs"

# Files an ordinary agent task must never change. The loop hashes these at start
# and halts if they change during an iteration. Humans change them deliberately.
PROTECTED_GLOBS = [
    "embr_harness/spec/gates.json",
    "embr_harness/spec/schemas/*.json",
    "embr_harness/harnesslib/*.py",
    "embr_harness/harness.py",
    ".claude/settings.json",
    ".claude/hooks/*",
]

STATUSES = ("UNKNOWN", "NOT_STARTED", "IN_PROGRESS", "PARTIAL", "FAILED", "BLOCKED", "STALE", "VERIFIED")


class HarnessError(RuntimeError):
    pass


def find_root(start: Path | None = None) -> Path:
    """Repository root = nearest ancestor containing embr_harness/spec/gates.json."""
    here = (start or Path.cwd()).resolve()
    for cand in [here, *here.parents]:
        if (cand / SPEC_GATES).is_file():
            return cand
    raise HarnessError("Cannot find embr_harness/spec/gates.json above " + str(here))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        if default is not None:
            return default
        raise HarnessError(f"Missing file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HarnessError(f"Invalid JSON in {path}: {exc}") from exc


def write_json_atomic(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def safe_rel(root: Path, rel: str) -> Path:
    """Resolve rel under root; refuse absolute paths and escapes."""
    p = Path(rel)
    if p.is_absolute():
        raise HarnessError(f"Absolute path not allowed: {rel}")
    full = (root / p).resolve()
    if full != root.resolve() and root.resolve() not in full.parents:
        raise HarnessError(f"Path escapes repository: {rel}")
    return full


def expand_globs(root: Path, patterns: Iterable[str]) -> list[Path]:
    out: set[Path] = set()
    for pat in patterns:
        if Path(pat).is_absolute() or ".." in Path(pat).parts:
            raise HarnessError(f"Unsafe glob: {pat}")
        for p in root.glob(pat):
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
                out.add(p)
    return sorted(out)


def hash_globs(root: Path, patterns: Iterable[str]) -> dict[str, str]:
    return {str(p.relative_to(root)): sha256_file(p) for p in expand_globs(root, patterns)}


def git(root: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise HarnessError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def is_git_repo(root: Path) -> bool:
    return subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root, capture_output=True).returncode == 0


def git_head(root: Path) -> str:
    return git(root, "rev-parse", "HEAD")


def git_dirty(root: Path) -> list[str]:
    out = git(root, "status", "--porcelain=v1", "-uall")
    return [line for line in out.splitlines() if line.strip()]


def glob_match(path: str, pattern: str) -> bool:
    """Match a repository path the way Path.glob does: `*` stays inside one directory, `**` spans none or more.

    fnmatch differs: there `src/**/*.py` misses `src/a.py`, so a change to that file would go unnoticed.
    """
    parts = pattern.split("/")
    rx = ""
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        if part == "**":
            rx += ".*" if last else "(?:[^/]+/)*"
        else:
            rx += re.escape(part).replace(r"\*", "[^/]*").replace(r"\?", "[^/]") + ("" if last else "/")
    return re.fullmatch(rx, path) is not None


def match_any(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(path, pat) for pat in patterns)


_NUM = (int, float)


def number_ok(value: Any) -> bool:
    import math

    return type(value) in _NUM and math.isfinite(value)


def threshold_ok(value: Any, rule: dict) -> bool:
    """Rules: {"min": x}, {"max": x}, {"eq": x}. Booleans never satisfy numeric rules."""
    if "eq" in rule:
        exp = rule["eq"]
        if isinstance(exp, bool):
            return type(value) is bool and value is exp
        if type(exp) in _NUM:
            return number_ok(value) and value == exp
        return value == exp
    if "min" in rule or "max" in rule:
        if not number_ok(value):
            return False
        if "min" in rule and value < rule["min"]:
            return False
        if "max" in rule and value > rule["max"]:
            return False
        return True
    return False


SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


def check_id(value: str, what: str = "id") -> str:
    if not SAFE_ID.match(value or ""):
        raise HarnessError(f"Invalid {what}: {value!r}")
    return value
