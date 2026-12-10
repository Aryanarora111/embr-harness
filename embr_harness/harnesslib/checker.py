"""Objective gate checking.

`check`  : unsigned dry run any agent may use for feedback (in place or at a commit).
`verify` : re-executes every check of a gate in a fresh detached git worktree at a
           commit, then writes an HMAC-signed record. Needs the signing key, which
           sandboxed agents cannot read. The bounded loop runs it, never the agent.
`status` : derives each gate's status from signed records, current file hashes,
           frozen-test hashes, dependency status and the task ledger. A record that
           no longer matches the current gate definition or inputs is STALE (reopened).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import xml.etree.ElementTree as ET
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from . import signing
from .common import (
    FROZEN_TESTS, HARNESS_VERSION, RUNS_DIR, STATE_DIR, VERIFICATIONS_DIR, HarnessError,
    expand_globs, git, git_head, hash_globs, load_json, match_any, safe_rel, sha256_bytes,
    threshold_ok, utc_now, write_json_atomic,
)
from .spec import gate_hash, gate_map, load_spec, topo_order
from . import tasks as tasks_mod

VERIFIED_DIR = STATE_DIR / "verified"
PYTEST_RE = {k: re.compile(rf"(\d+) {k}") for k in ("passed", "failed", "error", "errors", "skipped")}


# ---------------------------------------------------------------- execution
def _run_shell(cmd: str, cwd: Path, timeout_s: int, log_dir: Path, name: str, env_extra: dict | None) -> dict:
    log_dir.mkdir(parents=True, exist_ok=True)
    out_path = log_dir / f"{name}.log"
    env = dict(os.environ)
    env.setdefault("EMBR_PYTHON", "python3")
    env["EMBR_CHECK_ROOT"] = str(cwd)
    env.update({k: str(v) for k, v in (env_extra or {}).items()})
    start = time.monotonic()
    with out_path.open("w") as f:
        f.write(f"$ {cmd}\n# cwd={cwd}\n")
        f.flush()
        proc = subprocess.Popen(["bash", "-c", cmd], cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                                env=env, start_new_session=True)
        try:
            code = proc.wait(timeout=timeout_s)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                    proc.wait(timeout=5)
                    break
                except (subprocess.TimeoutExpired, ProcessLookupError):
                    continue
            code = -9
    text = out_path.read_text(errors="replace")
    return {"exit": code, "timed_out": timed_out, "seconds": round(time.monotonic() - start, 3),
            "log": str(out_path), "output_sha256": sha256_bytes(text.encode()), "_text": text}


def _junit_counts(path: Path) -> dict | None:
    """Sum testsuite counts from a pytest JUnit XML file; None if absent or unreadable."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    tot = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for st in suites:
        for k in tot:
            tot[k] += int(st.get(k, 0) or 0)
    passed = tot["tests"] - tot["failures"] - tot["errors"] - tot["skipped"]
    return {"passed": passed, "failed": tot["failures"], "error": tot["errors"], "errors": 0,
            "skipped": tot["skipped"], "source": "junit"}


def run_check(c: dict, work: Path, log_dir: Path) -> dict:
    t = c["type"]
    cid = c.get("id", t)
    res: dict[str, Any] = {"id": cid, "type": t, "ok": False, "detail": ""}
    cwd = safe_rel(work, c.get("cwd", "."))
    timeout = int(c.get("timeout_s", 600))
    if t in {"command", "metrics", "pytest"}:
        cmd = c["cmd"]
        junit = log_dir / f"{cid}.junit.xml"
        if t == "pytest":
            # Counts come from JUnit XML: repositories may set addopts=-q, and "-q -q" hides the summary line.
            junit.unlink(missing_ok=True)
            cmd = f"{cmd} --junitxml={shlex.quote(str(junit.resolve()))}"
        r = _run_shell(cmd, cwd, timeout, log_dir, cid, c.get("env"))
        text = r.pop("_text")
        res.update(r)
        if r["timed_out"]:
            res["detail"] = f"timed out after {timeout}s"
            return res
        if t == "command":
            res["ok"] = r["exit"] == int(c.get("expect_exit", 0))
            res["detail"] = f"exit {r['exit']}"
        elif t == "pytest":
            counts = _junit_counts(junit)
            if counts is None:
                tail = "\n".join(text.splitlines()[-30:])
                counts = {k: max([int(m) for m in PYTEST_RE[k].findall(tail)] or [0]) for k in PYTEST_RE}
                counts["source"] = "summary line"
            failed = counts["failed"] + counts["error"] + counts["errors"]
            res["counts"] = counts
            skipped_ok = "max_skipped" not in c or counts["skipped"] <= int(c["max_skipped"])
            res["ok"] = (r["exit"] == 0 and counts["passed"] >= c["min_passed"]
                         and failed <= int(c.get("max_failed", 0)) and skipped_ok)
            res["detail"] = (f"exit {r['exit']} passed={counts['passed']} (min {c['min_passed']}) failed={failed} "
                             f"skipped={counts['skipped']} [{counts.get('source')}]")
        else:  # metrics
            if r["exit"] != 0:
                res["detail"] = f"metrics command exit {r['exit']}"
                return res
            try:
                mpath = safe_rel(work, c["metrics_file"])
                metrics = json.loads(mpath.read_text())
            except (OSError, json.JSONDecodeError, HarnessError) as exc:
                res["detail"] = f"cannot read metrics: {exc}"
                return res
            if not isinstance(metrics, dict):
                res["detail"] = "metrics file must hold a JSON object"
                return res
            bad = {k: metrics.get(k) for k, rule in c["thresholds"].items() if not threshold_ok(metrics.get(k), rule)}
            res["metrics"] = {k: metrics.get(k) for k in c["thresholds"]}
            res["ok"] = not bad
            res["detail"] = "all thresholds met" if not bad else f"failed thresholds: {bad}"
        return res
    if t == "files":
        missing, badkeys = [], []
        for pat in c["paths"]:
            found = expand_globs(work, [pat])
            if not found:
                missing.append(pat)
            for p in found:
                if c.get("json_keys"):
                    try:
                        obj = json.loads(p.read_text())
                        for k in c["json_keys"]:
                            if not isinstance(obj, dict) or obj.get(k) in (None, "", []):
                                badkeys.append(f"{p.relative_to(work)}:{k}")
                    except (OSError, json.JSONDecodeError):
                        badkeys.append(f"{p.relative_to(work)}:<invalid json>")
        res["ok"] = not missing and not badkeys
        res["detail"] = "ok" if res["ok"] else f"missing={missing} bad_keys={badkeys}"
        return res
    if t in {"forbid_regex", "require_regex"}:
        pat = re.compile(c["pattern"])
        hits = []
        for p in expand_globs(work, [c["glob"]]):
            rel = str(p.relative_to(work))
            if match_any(rel, c.get("allow_files", [])):
                continue
            for i, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if pat.search(line):
                    hits.append(f"{rel}:{i}")
        if t == "forbid_regex":
            res["ok"] = not hits
            res["detail"] = "no forbidden matches" if not hits else f"forbidden pattern at {hits[:20]}"
        else:
            need = int(c.get("min_matches", 1))
            res["ok"] = len(hits) >= need
            res["detail"] = f"{len(hits)} matches (min {need})"
        return res
    res["detail"] = "unsupported check type"
    return res


# ---------------------------------------------------------------- worktree
class Worktree:
    def __init__(self, root: Path, commit: str):
        self.root, self.commit, self.path = root, commit, None

    def __enter__(self) -> Path:
        base = Path(tempfile.mkdtemp(prefix="embr-verify-"))
        self.path = base / "wt"
        git(self.root, "worktree", "add", "--detach", str(self.path), self.commit)
        return self.path

    def __exit__(self, *exc) -> None:
        if self.path:
            subprocess.run(["git", "worktree", "remove", "--force", str(self.path)], cwd=self.root, capture_output=True)
            shutil.rmtree(self.path.parent, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=self.root, capture_output=True)


# ---------------------------------------------------------------- frozen tests
def frozen_ok(root_or_work: Path, gate: dict, lock: dict) -> tuple[bool, str]:
    pats = gate.get("frozen_tests") or []
    if not pats:
        return True, "no frozen tests required"
    entry = lock.get(gate["id"])
    if not entry or not entry.get("files"):
        return False, "frozen_tests required but not frozen (run: harness freeze-tests GATE --reason ...)"
    current = hash_globs(root_or_work, pats)
    if not current:
        return False, "frozen test globs match no files"
    if current != entry["files"]:
        changed = sorted(set(current.items()) ^ set(entry["files"].items()))
        return False, f"frozen tests changed or missing: {[c[0] for c in changed][:10]}"
    return True, "frozen tests match lock"


def freeze_tests(root: Path, gate_id: str, reason: str) -> dict:
    spec = load_spec(root)
    gate = gate_map(spec).get(gate_id)
    if not gate:
        raise HarnessError(f"unknown gate {gate_id}")
    if not gate.get("frozen_tests"):
        raise HarnessError(f"{gate_id} declares no frozen_tests")
    if len(reason.strip()) < 10:
        raise HarnessError("--reason must explain the freeze (>= 10 chars)")
    files = hash_globs(root, gate["frozen_tests"])
    if not files:
        raise HarnessError("no files match frozen_tests globs; write the acceptance tests first")
    lock = load_json(root / FROZEN_TESTS, default={})
    prev = lock.get(gate_id)
    history = (prev or {}).get("history", [])
    if prev:
        history.append({"files": prev.get("files"), "reason": prev.get("reason"), "at": prev.get("at")})
    lock[gate_id] = {"files": files, "reason": reason, "at": utc_now(), "history": history[-20:]}
    write_json_atomic(root / FROZEN_TESTS, lock)
    return lock[gate_id]


# ---------------------------------------------------------------- verifier records
def verifier_ok(root: Path, gate: dict, commit: str, ledger: dict) -> tuple[bool, str]:
    if not gate.get("requires_verifier", True):
        return True, "verifier not required"
    path = root / VERIFICATIONS_DIR / f"{gate['id']}.json"
    if not path.exists():
        return False, f"missing independent verification record {path.relative_to(root)}"
    try:
        rec = json.loads(path.read_text())
    except json.JSONDecodeError:
        return False, "verification record is not valid JSON"
    if rec.get("verdict") != "PASS":
        return False, f"verifier verdict is {rec.get('verdict')!r}, not PASS"
    rc = str(rec.get("commit", ""))
    if not re.fullmatch(r"[0-9a-f]{40}", rc):
        return False, "verification record needs full 40-hex commit"
    if rc != commit:
        # allowed only if none of the gate inputs changed between rc and commit
        if subprocess.run(["git", "merge-base", "--is-ancestor", rc, commit], cwd=root).returncode != 0:
            return False, "verified commit is not an ancestor of the commit under verification"
        changed = git(root, "diff", "--name-only", rc, commit).splitlines()
        pats = list(gate.get("inputs", [])) + list(gate.get("frozen_tests", []))
        touched = [c for c in changed if match_any(c, pats)]
        if touched:
            return False, f"inputs changed since verifier's commit: {touched[:10]}"
    vt = rec.get("verifier_task")
    builders = set(rec.get("builder_tasks") or [])
    task = tasks_mod.find(ledger, vt) if vt else None
    if not task:
        return False, "verifier_task not found in task ledger"
    if task.get("role") != "verifier":
        return False, f"verifier_task role is {task.get('role')!r}"
    if vt in builders:
        return False, "verifier task is also listed as a builder task"
    vsess = task.get("session")
    if not vsess or vsess != rec.get("session"):
        return False, "verifier task must record its session (harness task update --id T --session S) matching the record"
    others = [tasks_mod.find(ledger, b) for b in builders]
    others += [t for t in ledger.get("tasks", []) if t.get("gate") == gate["id"] and t.get("role") != "verifier"]
    for bt in others:
        if bt and bt.get("session") and bt.get("session") == vsess:
            return False, f"verifier ran in the same session as task {bt.get('id')}"
    if not rec.get("commands_run"):
        return False, "verifier record must list commands_run"
    return True, "independent verifier PASS"


# ---------------------------------------------------------------- main API
def check_gate(root: Path, gate_id: str, commit: str | None = None, in_place: bool = True) -> dict:
    spec = load_spec(root)
    gate = gate_map(spec).get(gate_id)
    if not gate:
        raise HarnessError(f"unknown gate {gate_id}")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_dir = root / RUNS_DIR / "checks" / gate_id / stamp
    lock = load_json(root / FROZEN_TESTS, default={})

    def run_all(work: Path) -> dict:
        results = [run_check(c, work, log_dir) for c in gate["checks"]]
        fok, fmsg = frozen_ok(work, gate, lock)
        return {"checks": results, "frozen": {"ok": fok, "detail": fmsg},
                "inputs": hash_globs(work, gate.get("inputs", []))}

    if in_place or commit is None:
        body = run_all(root)
        body["commit"] = None if in_place else commit
    else:
        with Worktree(root, commit) as wt:
            body = run_all(wt)
        body["commit"] = commit
    body.update({"gate": gate_id, "at": utc_now(), "log_dir": str(log_dir.relative_to(root))})
    body["checks_ok"] = all(r["ok"] for r in body["checks"]) and body["frozen"]["ok"]
    return body


def verify_gate(root: Path, gate_id: str, commit: str | None = None) -> dict:
    key = signing.load_key(root, create=True)
    commit = commit or git_head(root)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        commit = git(root, "rev-parse", commit)
    spec = load_spec(root)
    gates = gate_map(spec)
    gate = gates[gate_id]
    st = compute_status(root)
    deps_bad = [d for d in gate["depends_on"] if st[d]["status"] != "VERIFIED"]
    result = check_gate(root, gate_id, commit=commit, in_place=False)
    ledger = tasks_mod.load(root)
    vok, vmsg = verifier_ok(root, gate, commit, ledger)
    passed = result["checks_ok"] and vok and not deps_bad
    summary = {
        "gate": gate_id, "commit": commit, "passed": passed, "deps_unverified": deps_bad,
        "verifier": {"ok": vok, "detail": vmsg}, "checks": [
            {k: v for k, v in r.items() if k in ("id", "type", "ok", "detail", "exit", "metrics", "counts", "output_sha256", "seconds")}
            for r in result["checks"]], "frozen": result["frozen"], "log_dir": result["log_dir"],
    }
    if passed:
        record = {
            "gate": gate_id, "commit": commit, "gate_hash": gate_hash(gate), "inputs": result["inputs"],
            "frozen": (load_json(root / FROZEN_TESTS, default={}).get(gate_id) or {}).get("files", {}),
            "checks": summary["checks"], "verifier": vmsg, "verified_at": utc_now(),
            "harness_version": HARNESS_VERSION, "signer_key_id": signing.repo_key_id(root),
        }
        write_json_atomic(root / VERIFIED_DIR / f"{gate_id}.json", signing.sign(record, key))
    return summary


def compute_status(root: Path) -> dict[str, dict]:
    spec = load_spec(root)
    gates = gate_map(spec)
    key = signing.load_key(root, create=False)
    lock = load_json(root / FROZEN_TESTS, default={})
    ledger = tasks_mod.load(root)
    out: dict[str, dict] = {}
    for gid in topo_order(spec):
        g = gates[gid]
        rec_path = root / VERIFIED_DIR / f"{gid}.json"
        info: dict[str, Any] = {"status": "UNKNOWN", "reason": "no evidence yet", "priority": g["priority"]}
        deps_ok = all(out[d]["status"] == "VERIFIED" for d in g["depends_on"])
        if g.get("target_only"):
            info = {"status": "VERIFIED" if deps_ok else "NOT_STARTED", "priority": g["priority"],
                    "reason": "all dependencies verified" if deps_ok else "aggregate target; dependencies pending"}
            out[gid] = info
            continue
        if rec_path.exists():
            try:
                rec = json.loads(rec_path.read_text())
            except json.JSONDecodeError:
                rec = {}
            problems = []
            if not signing.signature_ok(rec, key):
                problems.append("signature invalid or key unavailable (re-run verify via the loop)")
            if rec.get("gate_hash") != gate_hash(g):
                problems.append("gate definition changed since verification")
            if rec.get("inputs") != hash_globs(root, g.get("inputs", [])):
                problems.append("inputs changed since verification")
            fok, fmsg = frozen_ok(root, g, lock)
            if not fok:
                problems.append(fmsg)
            if not deps_ok:
                problems.append("a dependency is not VERIFIED")
            info = ({"status": "VERIFIED", "reason": f"signed at {rec.get('commit', '')[:10]}", "priority": g["priority"]}
                    if not problems else {"status": "STALE", "reason": "; ".join(problems), "priority": g["priority"]})
        else:
            ts = tasks_mod.gate_status(ledger, gid)
            if ts:
                info = {"status": ts, "reason": "from task ledger", "priority": g["priority"]}
        info["ready"] = deps_ok and info["status"] not in ("VERIFIED", "BLOCKED")
        out[gid] = info
    return out


def ready_gates(root: Path) -> list[str]:
    st = compute_status(root)
    return sorted((g for g, i in st.items() if i.get("ready")), key=lambda g: (st[g]["priority"], g))
