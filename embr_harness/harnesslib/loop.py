"""Bounded fresh-context execution loop around `claude -p`.

One iteration = one fresh chief session that reads durable state, selects work,
delegates to specialists, records a handoff, and nominates gates for verification.
Outside Claude, the loop then (1) halts if protected files changed, (2) runs signed
verification for nominated gates, (3) commits the iteration on a local work branch
and tags a checkpoint, (4) writes a progress report, (5) decides whether to continue.

Never pushes, never merges, never uses bypassPermissions, never deletes user work.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import checker, jobs
from .common import (
    FROZEN_TESTS, HARNESS_DIR, NOMINATIONS_FILE, PROTECTED_GLOBS, RUNS_DIR, STATE_DIR, STOP_FILE, HarnessError,
    git, git_dirty, git_head, hash_globs, is_git_repo, load_json, utc_now, write_json_atomic,
)

LOCK_NAME = "embr-loop.lock"  # stored inside .git/ so it never dirties the tree
ALLOWED_MODES = {"default", "acceptEdits", "auto", "dontAsk", "plan"}  # bypassPermissions deliberately absent
LIMIT_PATTERNS = re.compile(
    r"(usage limit|limit reached|rate[_ ]limit|resets? at|out of (extra )?usage|quota exceeded|too many requests|\b429\b)",
    re.IGNORECASE)
AUTH_PATTERNS = re.compile(r"(authentication[_ ](failed|error)|not (logged|signed) in|isn.t signed in|please run /login|invalid api key|oauth)", re.IGNORECASE)

MAX_NOMINATIONS = 4  # signed verifications per iteration
BOOKKEEPING = ("embr_harness/state/", "embr_harness/runs/")  # rewriting notes is not progress ...
WORK_RECORDS = ("embr_harness/state/tasks.json", "embr_harness/state/experiments.jsonl")  # ... but these record work

EXIT_TARGET, EXIT_BUDGET, EXIT_ERROR, EXIT_LIMIT, EXIT_TAMPER, EXIT_STOPPED = 0, 1, 2, 3, 4, 5


@dataclass
class LoopConfig:
    minutes: float = 120
    iterations: int = 12
    model: str = "opus"
    fallback_model: str | None = "sonnet"
    effort: str = "high"
    permission_mode: str = "acceptEdits"
    max_turns: int = 200
    target: str = "demo"
    branch: str | None = None
    claude_bin: str = "claude"
    agent: str = "embr-chief"
    max_no_progress: int = 2
    max_failures: int = 2
    wait_on_limit_min: float = 0
    resume_dirty: bool = False
    keep_jobs: bool = False
    iteration_minutes: float = 60  # hard cap per Claude session (fresh context each iteration)
    extra_args: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- lock
def lock_path(root: Path) -> Path:
    gd = Path(git(root, "rev-parse", "--git-dir"))
    return (gd if gd.is_absolute() else root / gd) / LOCK_NAME


def acquire_lock(root: Path) -> Path:
    path = lock_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            info = json.loads(path.read_text())
            pid = int(info.get("pid", 0))
            os.kill(pid, 0)
            raise HarnessError(f"another loop is running (pid {pid}); stop it or run `harness recover`")
        except (ProcessLookupError, ValueError, json.JSONDecodeError):
            path.unlink()  # stale lock from a crashed loop
        except PermissionError:
            raise HarnessError("lock held by another user's process")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as f:
        json.dump({"pid": os.getpid(), "started": utc_now()}, f)
    return path


# ---------------------------------------------------------------- stream parsing
def parse_stream(log_text: str) -> dict:
    """Extract the result event and error signals from stream-json/json output."""
    info = {"result": None, "is_error": None, "subtype": None, "num_turns": None, "cost_usd": None,
            "limit_hit": False, "auth_error": False, "session_id": None}
    for line in log_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            if LIMIT_PATTERNS.search(line):
                info["limit_hit"] = True
            if AUTH_PATTERNS.search(line):
                info["auth_error"] = True
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("session_id"):
            info["session_id"] = ev["session_id"]
        if ev.get("type") == "system" and ev.get("subtype") == "api_retry" and ev.get("error") == "rate_limit":
            info["limit_hit"] = True
        if ev.get("type") == "system" and ev.get("error") in {"authentication_failed", "oauth_org_not_allowed"}:
            info["auth_error"] = True
        if ev.get("type") == "result":
            info.update(result=ev.get("result"), is_error=ev.get("is_error"), subtype=ev.get("subtype"),
                        num_turns=ev.get("num_turns"), cost_usd=ev.get("total_cost_usd"))
            text = str(ev.get("result") or "")
            if ev.get("is_error") and LIMIT_PATTERNS.search(text):
                info["limit_hit"] = True
            if ev.get("is_error") and AUTH_PATTERNS.search(text):
                info["auth_error"] = True
    return info


# ---------------------------------------------------------------- helpers
def protected_snapshot(root: Path) -> dict[str, str]:
    return hash_globs(root, PROTECTED_GLOBS)


def frozen_snapshot(root: Path) -> dict[str, dict]:
    """The locked test hashes per gate."""
    return {g: e.get("files", {}) for g, e in load_json(root / FROZEN_TESTS, default={}).items()}


def refrozen(before: dict[str, dict], after: dict[str, dict]) -> list[str]:
    """Gates whose existing lock was changed or dropped. A first freeze is normal work and is not listed."""
    return sorted(g for g, files in before.items() if after.get(g) != files)


def made_progress(root: Path, before: str, after: str) -> bool:
    """True when commits since `before` changed anything besides the agent's own notes."""
    changed = git(root, "diff", "--name-only", before, after).splitlines()
    return any(p in WORK_RECORDS or not p.startswith(BOOKKEEPING) for p in changed)


def why_not_verified(res: dict) -> str:
    """One line on what stopped a signed verification."""
    parts = [f"{c['id']}: {c['detail']}" for c in res["checks"] if not c["ok"]]
    parts += [res[k]["detail"] for k in ("frozen", "inputs_found", "verifier") if not res[k]["ok"]]
    if res["deps_unverified"]:
        parts.append("dependencies not verified: " + ", ".join(res["deps_unverified"]))
    return "; ".join(parts).replace("|", "/").replace("\n", " ")[:400]


def build_prompt(root: Path, cfg: LoopConfig, iteration: int, remaining_s: int, status: dict, ready: list[str]) -> str:
    base = (root / HARNESS_DIR / "prompts" / "ITERATION.md").read_text()
    counts: dict[str, int] = {}
    for info in status.values():
        counts[info["status"]] = counts.get(info["status"], 0) + 1
    stale = [g for g, i in status.items() if i["status"] == "STALE"]
    lines = [
        base,
        "",
        "## Loop-provided facts (computed outside Claude; do not edit)",
        f"- Iteration {iteration} of at most {cfg.iterations}; wall-clock budget left for this iteration: {remaining_s} s.",
        f"- Target: {cfg.target}. Gate status counts: {json.dumps(counts, sort_keys=True)}.",
        f"- Ready gates by priority: {', '.join(ready[:8]) or 'none'}.",
        f"- STALE (reopened) gates: {', '.join(stale) or 'none'}.",
        "- Finish by writing embr_harness/state/NEXT_PROMPT_CONTEXT.md and, if a gate is ready for signed",
        "  verification, list it in embr_harness/state/nominations.json as {\"gates\": [\"GATE_ID\"]}.",
        "- Do not start any job that cannot finish inside the remaining budget; use `harness job run` for long work.",
    ]
    return "\n".join(lines)


def commit_iteration(root: Path, message: str) -> str | None:
    if not git_dirty(root):
        return None
    git(root, "add", "-A")
    if not git(root, "diff", "--cached", "--name-only"):
        return None
    git(root, "-c", "user.name=embr-loop", "-c", "user.email=embr-loop@localhost", "commit", "-q", "-m", message)
    return git_head(root)


def ensure_branch(root: Path, cfg: LoopConfig) -> str:
    current = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if cfg.branch:
        exists = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{cfg.branch}"],
                                cwd=root, capture_output=True).returncode == 0
        if current != cfg.branch:
            git(root, "switch", cfg.branch) if exists else git(root, "switch", "-c", cfg.branch)
        return cfg.branch
    if current in {"main", "master", "HEAD"}:
        raise HarnessError(f"refusing to commit on '{current}'. Pass --branch embr/auto-YYYYMMDD (created if missing).")
    return current


def write_report(root: Path, run_dir: Path, rows: list[dict], final: dict) -> Path:
    path = root / STATE_DIR / "loop_reports" / f"{run_dir.name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    out = [f"# Loop run {run_dir.name}", "", f"Generated {utc_now()} by the harness (not by Claude).", "",
           "| # | exit | turns | cost est. USD | commit | verified now | note |", "|---|---|---|---|---|---|---|"]
    refused = [f"- iteration {r['i']}, `{g}`: {why}" for r in rows for g, why in r.get("refused", {}).items()]
    for r in rows:
        out.append(f"| {r['i']} | {r.get('exit')} | {r.get('turns')} | {r.get('cost')} | {str(r.get('commit') or '')[:10]} | "
                   f"{', '.join(r.get('verified', [])) or '-'} | {r.get('note', '')} |")
    if refused:
        out += ["", "## Nominated but not verified", "", *refused]
    out += ["", "## Final gate status", ""]
    for g, info in final.items():
        out.append(f"- `{g}`: **{info['status']}** ({info.get('reason', '')})")
    path.write_text("\n".join(out) + "\n")
    return path


# ---------------------------------------------------------------- main loop
def run_loop(root: Path, cfg: LoopConfig) -> int:
    if cfg.permission_mode not in ALLOWED_MODES:
        raise HarnessError(f"permission mode {cfg.permission_mode!r} not allowed (bypassPermissions is never used)")
    if not (0 < cfg.minutes <= 600) or not (1 <= cfg.iterations <= 40):
        raise HarnessError("limits: minutes in (0, 600], iterations in [1, 40]")
    if not is_git_repo(root):
        raise HarnessError("run inside a git repository")
    claude = shutil.which(cfg.claude_bin) or (cfg.claude_bin if Path(cfg.claude_bin).is_file() else None)
    if not claude:
        raise HarnessError(f"Claude CLI not found ({cfg.claude_bin}). Install and sign in first.")
    if (root / STOP_FILE).exists():
        print(f"STOP file present ({STOP_FILE}); remove it to run.")
        return EXIT_STOPPED
    lock = acquire_lock(root)
    try:
        branch = ensure_branch(root, cfg)
        dirty = git_dirty(root)
        if dirty:
            if not cfg.resume_dirty:
                raise HarnessError("working tree has uncommitted changes. Commit or stash them yourself, "
                                   "or pass --resume-dirty to commit them on the work branch as recovered work.")
            commit_iteration(root, "embr-loop: recover uncommitted work found at loop start")
        spec_target = load_json(root / "embr_harness/spec/gates.json")["targets"].get(cfg.target)
        if not spec_target:
            raise HarnessError(f"unknown target {cfg.target}")
        deadline = time.monotonic() + cfg.minutes * 60
        run_dir = root / RUNS_DIR / "loop" / time.strftime("%Y%m%d-%H%M%S")
        run_dir.mkdir(parents=True, exist_ok=False)
        protected = protected_snapshot(root)
        frozen = frozen_snapshot(root)
        rows: list[dict] = []
        no_progress = failures = 0
        code = EXIT_BUDGET
        print(f"[embr-loop] branch={branch} run={run_dir.relative_to(root)} target={cfg.target}", flush=True)
        for i in range(1, cfg.iterations + 1):
            if (root / STOP_FILE).exists():
                print("[embr-loop] STOP file found; stopping before next iteration.")
                code = EXIT_STOPPED
                break
            remaining = int(deadline - time.monotonic())
            if remaining < 120:
                print("[embr-loop] under 2 minutes left; stopping.")
                break
            status = checker.compute_status(root)
            if status[spec_target]["status"] == "VERIFIED":
                print(f"[embr-loop] target {cfg.target} VERIFIED.")
                code = EXIT_TARGET
                break
            ready = checker.ready_gates(root)
            if not ready and not any(s["status"] == "STALE" for s in status.values()):
                print("[embr-loop] no ready gates; external blockers likely. See status.")
                break
            before_head = git_head(root)
            before_status = {g: s["status"] for g, s in status.items()}
            prompt = build_prompt(root, cfg, i, remaining - 60, status, ready)
            (root / NOMINATIONS_FILE).unlink(missing_ok=True)
            log_path = run_dir / f"iteration-{i:02d}.jsonl"
            cmd = [claude, "-p", prompt, "--agent", cfg.agent, "--model", cfg.model, "--effort", cfg.effort,
                   "--permission-mode", cfg.permission_mode,
                   "--output-format", "stream-json", "--verbose", *cfg.extra_args]
            if cfg.max_turns > 0:  # 0 omits the flag (documented, but hidden from --help in some CLI versions)
                cmd += ["--max-turns", str(cfg.max_turns)]
            if cfg.fallback_model:
                cmd += ["--fallback-model", cfg.fallback_model]
            print(f"[embr-loop] iteration {i}: ready={ready[:3]} log={log_path.relative_to(root)}", flush=True)
            with log_path.open("w") as f:
                proc = subprocess.Popen(cmd, cwd=root, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
                timed_out = False
                try:
                    rc = proc.wait(timeout=max(1.0, min(remaining - 60, cfg.iteration_minutes * 60)))
                except subprocess.TimeoutExpired:
                    timed_out = True
                except KeyboardInterrupt:
                    timed_out = True
                    print("[embr-loop] interrupted by user")
                if timed_out:
                    for sig in (signal.SIGTERM, signal.SIGKILL):
                        try:
                            os.killpg(proc.pid, sig)
                            proc.wait(timeout=10)
                            break
                        except (ProcessLookupError, subprocess.TimeoutExpired):
                            continue
                    rc = -9
            info = parse_stream(log_path.read_text(errors="replace"))
            row = {"i": i, "exit": rc, "turns": info["num_turns"], "cost": info["cost_usd"], "verified": [], "refused": {}}
            # 1. tamper check before trusting anything else
            now_protected = protected_snapshot(root)
            if now_protected != protected:
                changed = sorted(set(now_protected.items()) ^ set(protected.items()))
                row["note"] = "PROTECTED FILES CHANGED: " + ", ".join(sorted({c[0] for c in changed}))
                rows.append(row)
                print("[embr-loop] protected files changed during iteration; halting for human review:", row["note"])
                code = EXIT_TAMPER
                break
            try:
                now_frozen = frozen_snapshot(root)
                changed_locks = refrozen(frozen, now_frozen)
            except (HarnessError, AttributeError):
                changed_locks = ["(lock file unreadable)"]
            if changed_locks:
                row["note"] = "FROZEN TESTS RE-FROZEN: " + ", ".join(changed_locks)
                rows.append(row)
                print("[embr-loop] acceptance tests that were already frozen changed; halting for human review:", row["note"])
                code = EXIT_TAMPER
                break
            frozen = now_frozen
            if info["auth_error"]:
                row["note"] = "authentication problem; sign in again (claude /login)"
                rows.append(row)
                code = EXIT_ERROR
                break
            # 2. signed verification of nominated gates (loop holds the key; agents do not)
            try:
                noms = load_json(root / NOMINATIONS_FILE, default={"gates": []}).get("gates", [])
            except HarnessError:
                noms = []
            (root / NOMINATIONS_FILE).unlink(missing_ok=True)  # consumed; never committed
            commit_iteration(root, f"embr-loop: iteration {i} work (pre-verification)")
            noms = [g for g in noms if isinstance(g, str)] if isinstance(noms, list) else []
            for gid in noms[MAX_NOMINATIONS:]:
                row["refused"][gid] = f"not run: at most {MAX_NOMINATIONS} verifications per iteration; nominate it again"
            for gid in noms[:MAX_NOMINATIONS]:
                if gid not in status:
                    row["refused"][gid] = "unknown gate"
                    continue
                try:
                    res = checker.verify_gate(root, gid)
                    if res["passed"]:
                        row["verified"].append(gid)
                    else:
                        row["refused"][gid] = why_not_verified(res)
                        (run_dir / f"verify-{i:02d}-{gid}.json").write_text(json.dumps(res, indent=2))
                except HarnessError as exc:
                    row["refused"][gid] = f"verification could not run: {exc}"
                    (run_dir / f"verify-{i:02d}-{gid}.err").write_text(str(exc))
            commit_iteration(root, f"embr-loop: iteration {i} signed verification records")
            head = git_head(root)
            row["commit"] = head if head != before_head else None
            if row["commit"]:
                subprocess.run(["git", "tag", "-f", f"embr-ckpt/{run_dir.name}/{i:02d}", head], cwd=root, capture_output=True)
            if not cfg.keep_jobs:
                jobs.reap_overdue(root)
            after_status = {g: s["status"] for g, s in checker.compute_status(root).items()}
            progressed = made_progress(root, before_head, head) or after_status != before_status
            no_progress = 0 if progressed else no_progress + 1
            if info["limit_hit"]:
                row["note"] = "usage/rate limit detected"
                rows.append(row)
                if cfg.wait_on_limit_min > 0 and time.monotonic() + cfg.wait_on_limit_min * 60 < deadline - 300:
                    print(f"[embr-loop] usage limit; waiting {cfg.wait_on_limit_min} min as configured.")
                    time.sleep(cfg.wait_on_limit_min * 60)
                    continue
                print("[embr-loop] usage limit reached; state saved. Re-run later (limits reset on Anthropic's schedule).")
                code = EXIT_LIMIT
                break
            if rc != 0 or info["is_error"] is not False:
                failures += 1
                row["note"] = (f"claude exit {rc}, subtype {info['subtype']}" + (" (timeout)" if rc == -9 else "")
                               + (", no result event" if info["is_error"] is None else ""))
            else:
                failures = 0
                row.setdefault("note", "ok")
            rows.append(row)
            if failures >= cfg.max_failures:
                print("[embr-loop] repeated Claude failures; stopping. Inspect logs.")
                code = EXIT_ERROR
                break
            if no_progress >= cfg.max_no_progress:
                print("[embr-loop] no progress for consecutive iterations; stopping.")
                break
        final = checker.compute_status(root)
        if final[spec_target]["status"] == "VERIFIED":
            code = EXIT_TARGET
        report = write_report(root, run_dir, rows, final)
        if not cfg.keep_jobs:
            jobs.reap_overdue(root, all_jobs=False)
        print(f"[embr-loop] report: {report.relative_to(root)}  exit={code}")
        return code
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass
