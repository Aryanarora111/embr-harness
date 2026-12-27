#!/usr/bin/env python3
"""EMBR autonomous-engineering harness CLI (stdlib only).

Run from the repository root:  python3 embr_harness/harness.py <command> --help
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harnesslib import audit_repo, checker, envcheck, jobs, tasks, validate_agents  # noqa: E402
from harnesslib.common import (  # noqa: E402
    HARNESS_VERSION, STOP_FILE, HarnessError, find_root, git_dirty, is_git_repo, load_json,
)
from harnesslib.spec import load_spec, validate_spec  # noqa: E402


def cmd_status(a, root):
    st = checker.compute_status(root)
    if a.json:
        print(json.dumps(st, indent=2))
        return 0
    width = max(len(g) for g in st)
    for g, info in sorted(st.items(), key=lambda kv: (kv[1]["priority"], kv[0])):
        if a.brief and info["status"] in ("UNKNOWN", "NOT_STARTED") and not info.get("ready"):
            continue
        flag = " (ready)" if info.get("ready") else ""
        print(f"{g:<{width}}  {info['status']:<11}{flag}  {info.get('reason', '')}")
    return 0


def cmd_ready(a, root):
    r = checker.ready_gates(root)
    print("\n".join(r) if r else "NO_READY_GATE")
    return 0 if r else 1


def cmd_check(a, root):
    res = checker.check_gate(root, a.gate, commit=a.commit, in_place=a.commit is None)
    for c in res["checks"]:
        print(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['id']} ({c['type']}): {c['detail']}")
    print(f"[{'PASS' if res['frozen']['ok'] else 'FAIL'}] frozen-tests: {res['frozen']['detail']}")
    print(f"[{'PASS' if res['inputs_found']['ok'] else 'FAIL'}] inputs: {res['inputs_found']['detail']}")
    print(f"logs: {res['log_dir']}\nchecks_ok={res['checks_ok']} (unsigned dry run; only the loop signs VERIFIED)")
    return 0 if res["checks_ok"] else 1


def cmd_verify(a, root):
    if is_git_repo(root) and git_dirty(root) and not a.allow_dirty:
        print("note: uncommitted changes are NOT verified; verification uses the committed tree at", a.commit or "HEAD")
    res = checker.verify_gate(root, a.gate, commit=a.commit)
    print(json.dumps(res, indent=2))
    return 0 if res["passed"] else 1


def cmd_freeze(a, root):
    entry = checker.freeze_tests(root, a.gate, a.reason)
    print(f"froze {len(entry['files'])} test files for {a.gate}")
    return 0


def cmd_task(a, root):
    if a.action == "list":
        led = tasks.load(root)
        for t in led["tasks"]:
            if a.open and t["state"] in ("done", "cancelled"):
                continue
            print(f"{t['id']:<24} {t['state']:<12} {t['role']:<10} {t['gate']:<22} {t['objective'][:70]}")
        return 0
    if a.action == "new":
        t = tasks.create(root, task_id=a.id, gate=a.gate, role=a.role, objective=a.objective,
                         depends_on=a.depends_on or [], allowed_paths=a.allow or [], forbidden_paths=a.forbid or [],
                         acceptance=a.accept or [], budget_minutes=a.budget, hypothesis=a.hypothesis)
        print(json.dumps(t, indent=2))
        return 0
    if a.action == "update":
        t = tasks.update(root, a.id, state=a.state, session=a.session, note=a.note, handoff=a.handoff)
        print(f"{t['id']} -> {t['state']}")
        return 0
    return 2


def cmd_exp(a, root):
    if a.action == "add":
        rec = tasks.add_experiment(root, gate=a.gate, hypothesis=a.hypothesis, config=json.loads(a.config),
                                   outcome=a.outcome, evidence=a.evidence, lesson=a.lesson)
        print(f"recorded {rec['config_hash']}")
        return 0
    prior = tasks.prior_experiments(root, config=json.loads(a.config) if a.config else None, hypothesis=a.hypothesis)
    for p in prior:
        print(f"{p['at']} {p['outcome']:<12} {p['config_hash']} {p['hypothesis'][:60]} | lesson: {p['lesson'][:80]}")
    if prior and a.config:
        print("WARNING: identical configuration already tried. Change one controlled variable or justify a repeat.")
        return 1
    return 0


def cmd_job(a, root):
    if a.action == "run":
        cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
        meta = jobs.run_job(root, a.name, int(a.timeout), cmd, heavy=not a.light, detach=not a.wait)
        print(json.dumps(meta, indent=2))
        return 0 if meta.get("exit") in (None, 0) else 1
    if a.action == "list":
        for j in jobs.list_jobs(root):
            print(f"{j['id']:<40} alive={j['alive']} exit={j.get('exit')} heavy={j.get('heavy')}")
        return 0
    if a.action == "stop":
        print("stopped" if jobs.stop_job(root, a.name) else "not running")
        return 0
    if a.action == "reap":
        print("stopped:", jobs.reap_overdue(root, all_jobs=a.all))
        return 0
    return 2


def cmd_loop(a, root):
    from harnesslib.loop import LoopConfig, run_loop
    cfg = LoopConfig(minutes=a.minutes, iterations=a.iterations, model=a.model, fallback_model=a.fallback_model or None,
                     effort=a.effort, permission_mode=a.permission_mode, max_turns=a.max_turns, target=a.target,
                     branch=a.branch, claude_bin=a.claude_bin, max_no_progress=a.max_no_progress,
                     wait_on_limit_min=a.wait_on_limit, resume_dirty=a.resume_dirty, keep_jobs=a.keep_jobs,
                     iteration_minutes=a.iteration_minutes)
    return run_loop(root, cfg)


def cmd_recover(a, root):
    from harnesslib.loop import lock_path
    print(f"EMBR harness {HARNESS_VERSION} recovery report (read-only unless --clear-stale-lock)")
    lock = lock_path(root) if is_git_repo(root) else root / "none"
    if lock.exists():
        info = load_json(lock, default={})
        import os
        try:
            os.kill(int(info.get("pid", 0)), 0)
            print(f"- loop lock held by live pid {info.get('pid')}: a loop is running")
        except (ProcessLookupError, ValueError):
            print(f"- stale loop lock from pid {info.get('pid')}")
            if a.clear_stale_lock:
                lock.unlink()
                print("  removed stale lock")
    if (root / STOP_FILE).exists():
        print(f"- STOP file present: {STOP_FILE} (delete to allow loops)")
    if is_git_repo(root):
        d = git_dirty(root)
        print(f"- uncommitted paths: {len(d)}")
        for line in d[:30]:
            print("    " + line)
        if d:
            print("  To keep them as recovered work: harness loop --resume-dirty ... (commits on the work branch).")
            print("  Nothing is reset or deleted automatically.")
    alive = [j for j in jobs.list_jobs(root) if j["alive"]]
    print(f"- live jobs: {[j['id'] for j in alive]}")
    reports = sorted((root / "embr_harness/state/loop_reports").glob("*.md"))
    if reports:
        print(f"- last loop report: {reports[-1].relative_to(root)}")
    nxt = root / "embr_harness/state/NEXT_PROMPT_CONTEXT.md"
    if nxt.exists():
        print("- NEXT_PROMPT_CONTEXT.md (first 15 lines):")
        for line in nxt.read_text().splitlines()[:15]:
            print("    " + line)
    open_tasks = [t for t in tasks.load(root)["tasks"] if t["state"] == "in_progress"]
    print(f"- tasks still in_progress (likely interrupted): {[t['id'] for t in open_tasks]}")
    return 0


def cmd_env(a, root):
    rep = envcheck.env_report(root)
    for i in rep["items"]:
        mark = {True: "OK  ", False: "FAIL", None: "INFO"}[i["ok"]]
        print(f"[{mark}] {i['check']}: {i['detail']}" + (f"  -> {i['fix']}" if i["ok"] is False and i["fix"] else ""))
    return 0 if rep["ok"] else 1


def cmd_audit(a, root):
    target = Path(a.repo).expanduser().resolve() if a.repo else root
    rep = audit_repo.audit(target)
    out = Path(a.out).resolve() if a.out else None
    md = audit_repo.to_markdown(rep)
    if out:
        out.mkdir(parents=True, exist_ok=True)
        (out / "repo_audit.json").write_text(json.dumps(rep, indent=2))
        (out / "repo_audit.md").write_text(md)
        print(f"wrote {out}/repo_audit.md and .json")
    else:
        print(md)
    return 0


def cmd_validate(a, root):
    errs = validate_spec(load_json(root / "embr_harness/spec/gates.json"))
    errs += validate_agents.validate_all(root)
    for e in errs:
        print("ERROR:", e)
    print("validation OK" if not errs else f"{len(errs)} problems")
    return 0 if not errs else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="harness", description=__doc__)
    p.add_argument("--root", help="repository root (default: auto-detect)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status"); s.add_argument("--json", action="store_true"); s.add_argument("--brief", action="store_true"); s.set_defaults(f=cmd_status)
    s = sub.add_parser("ready"); s.set_defaults(f=cmd_ready)
    s = sub.add_parser("check", help="unsigned dry run of a gate's checks"); s.add_argument("gate"); s.add_argument("--commit"); s.set_defaults(f=cmd_check)
    s = sub.add_parser("verify", help="signed verification in a clean worktree (loop/human only)")
    s.add_argument("gate"); s.add_argument("--commit"); s.add_argument("--allow-dirty", action="store_true"); s.set_defaults(f=cmd_verify)
    s = sub.add_parser("freeze-tests"); s.add_argument("gate"); s.add_argument("--reason", required=True); s.set_defaults(f=cmd_freeze)
    s = sub.add_parser("task"); s.add_argument("action", choices=["list", "new", "update"]); s.add_argument("--id")
    s.add_argument("--gate"); s.add_argument("--role"); s.add_argument("--objective"); s.add_argument("--depends-on", nargs="*")
    s.add_argument("--allow", nargs="*"); s.add_argument("--forbid", nargs="*"); s.add_argument("--accept", nargs="*")
    s.add_argument("--budget", type=int, default=45); s.add_argument("--hypothesis"); s.add_argument("--state")
    s.add_argument("--session"); s.add_argument("--note"); s.add_argument("--handoff"); s.add_argument("--open", action="store_true")
    s.set_defaults(f=cmd_task)
    s = sub.add_parser("exp", help="failed/finished experiment memory"); s.add_argument("action", choices=["add", "check"])
    s.add_argument("--gate", default=""); s.add_argument("--hypothesis", default=""); s.add_argument("--config")
    s.add_argument("--outcome", default="inconclusive"); s.add_argument("--evidence", default=""); s.add_argument("--lesson", default="")
    s.set_defaults(f=cmd_exp)
    s = sub.add_parser("job"); s.add_argument("action", choices=["run", "list", "stop", "reap"]); s.add_argument("--name", default="job")
    s.add_argument("--timeout", default="3600"); s.add_argument("--light", action="store_true"); s.add_argument("--wait", action="store_true")
    s.add_argument("--all", action="store_true"); s.add_argument("cmd", nargs=argparse.REMAINDER); s.set_defaults(f=cmd_job)
    s = sub.add_parser("loop", help="bounded fresh-context loop around claude -p")
    s.add_argument("--minutes", type=float, default=120); s.add_argument("--iterations", type=int, default=12)
    s.add_argument("--model", default="opus"); s.add_argument("--fallback-model", default="sonnet")
    s.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    s.add_argument("--permission-mode", default="acceptEdits"); s.add_argument("--max-turns", type=int, default=200)
    s.add_argument("--target", default="demo"); s.add_argument("--branch"); s.add_argument("--claude-bin", default="claude")
    s.add_argument("--max-no-progress", type=int, default=2); s.add_argument("--wait-on-limit", type=float, default=0)
    s.add_argument("--iteration-minutes", type=float, default=60); s.add_argument("--resume-dirty", action="store_true"); s.add_argument("--keep-jobs", action="store_true"); s.set_defaults(f=cmd_loop)
    s = sub.add_parser("recover"); s.add_argument("--clear-stale-lock", action="store_true"); s.set_defaults(f=cmd_recover)
    s = sub.add_parser("env"); s.set_defaults(f=cmd_env)
    s = sub.add_parser("audit", help="read-only repository inventory"); s.add_argument("--repo"); s.add_argument("--out"); s.set_defaults(f=cmd_audit)
    s = sub.add_parser("validate", help="validate gates.json, agents and skills"); s.set_defaults(f=cmd_validate)
    a = p.parse_args(argv)
    try:
        root = Path(a.root).resolve() if a.root else find_root()
        if a.cmd not in ("env", "audit", "validate", "recover"):
            load_spec(root)
        return a.f(a, root)
    except HarnessError as exc:
        print(f"harness error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
