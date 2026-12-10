"""Harness tests on throwaway fixture repositories with a fake `claude` CLI.

Run: python3 -m pytest -q embr_harness/tests   (pytest only; no other deps)
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / "embr_harness"))

from harnesslib import checker, loop, signing, tasks  # noqa: E402
from harnesslib.common import HarnessError  # noqa: E402
from harnesslib.spec import validate_spec  # noqa: E402


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout


FIXTURE_SPEC = {
    "schema_version": 2,
    "targets": {"demo": "T_DEMO"},
    "gates": [
        {"id": "A", "title": "metric gate", "depends_on": [], "priority": 0, "inputs": ["src/*.py"],
         "frozen_tests": ["tests/test_a.py"], "requires_verifier": True,
         "checks": [
             {"id": "unit", "type": "pytest", "cmd": f"{sys.executable} -m pytest -q -p no:cacheprovider tests/test_a.py", "min_passed": 2},
             {"id": "m", "type": "metrics", "cmd": f"{sys.executable} src/measure.py", "metrics_file": "out/metrics.json",
              "thresholds": {"success_rate": {"min": 0.8}, "nonfinite": {"eq": 0}}},
             {"id": "no_teleport", "type": "forbid_regex", "glob": "src/*.py", "pattern": r"qpos\[.*\]\s*=", "allow_files": ["src/reset.py"]},
         ]},
        {"id": "B", "title": "depends on A", "depends_on": ["A"], "priority": 1, "inputs": ["src/b.txt"], "requires_verifier": False,
         "checks": [{"id": "file", "type": "files", "paths": ["src/b.txt"]}]},
        {"id": "T_DEMO", "title": "target", "depends_on": ["B"], "priority": 2, "checks": [], "target_only": True},
    ],
}


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBR_HARNESS_HOME", str(tmp_path / "home"))
    r = tmp_path / "repo"
    (r / "embr_harness").mkdir(parents=True)
    shutil.copytree(KIT / "embr_harness" / "harnesslib", r / "embr_harness" / "harnesslib")
    shutil.copy(KIT / "embr_harness" / "harness.py", r / "embr_harness" / "harness.py")
    (r / "embr_harness" / "prompts").mkdir()
    (r / "embr_harness" / "prompts" / "ITERATION.md").write_text("Fixture iteration prompt.\n")
    (r / "embr_harness" / "spec").mkdir()
    (r / "embr_harness" / "spec" / "gates.json").write_text(json.dumps(FIXTURE_SPEC))
    (r / "src").mkdir()
    (r / "tests").mkdir()
    (r / "src" / "measure.py").write_text(textwrap.dedent("""
        import json, os
        os.makedirs('out', exist_ok=True)
        rate = float(open('src/rate.txt').read())
        json.dump({'success_rate': rate, 'nonfinite': 0}, open('out/metrics.json', 'w'))
    """))
    (r / "src" / "rate.txt").write_text("0.9")
    (r / "tests" / "test_a.py").write_text("def test_one():\n    assert True\n\ndef test_two():\n    assert True\n")
    (r / ".gitignore").write_text("out/\nembr_harness/runs/\n__pycache__/\n")
    sh(r, "git", "init", "-q", "-b", "work")
    sh(r, "git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    sh(r, "git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")
    return r


def commit_all(r: Path, msg: str = "c") -> str:
    sh(r, "git", "add", "-A")
    sh(r, "git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", msg)
    return sh(r, "git", "rev-parse", "HEAD").strip()


def add_verifier(r: Path, gate: str, commit: str, verdict: str = "PASS", same_session: bool = False) -> None:
    tasks.create(r, task_id=f"build-{gate}", gate=gate, role="builder", objective=f"build {gate}")
    tasks.update(r, f"build-{gate}", session="s-builder")
    tasks.create(r, task_id=f"verify-{gate}", gate=gate, role="verifier", objective=f"verify {gate}")
    tasks.update(r, f"verify-{gate}", session="s-builder" if same_session else "s-verifier")
    rec = {"gate": gate, "commit": commit, "verdict": verdict, "verifier_task": f"verify-{gate}",
           "builder_tasks": [f"build-{gate}"], "commands_run": ["pytest tests/test_a.py"], "notes": "fixture",
           "session": "s-builder" if same_session else "s-verifier"}
    (r / "embr_harness/state/verifications").mkdir(parents=True, exist_ok=True)
    (r / f"embr_harness/state/verifications/{gate}.json").write_text(json.dumps(rec))


# ------------------------------------------------------------------ spec
def test_real_v5_spec_is_valid():
    spec = json.loads((KIT / "embr_harness/spec/gates.json").read_text())
    assert validate_spec(spec) == []


def test_spec_rejects_cycles_unknown_deps_and_empty_checks():
    bad = json.loads(json.dumps(FIXTURE_SPEC))
    bad["gates"][0]["depends_on"] = ["B"]
    assert any("cycle" in e for e in validate_spec(bad))
    bad = json.loads(json.dumps(FIXTURE_SPEC))
    bad["gates"][1]["depends_on"] = ["NOPE"]
    assert any("unknown dependency" in e for e in validate_spec(bad))
    bad = json.loads(json.dumps(FIXTURE_SPEC))
    bad["gates"][1]["checks"] = []
    assert any("objective check" in e for e in validate_spec(bad))
    bad = json.loads(json.dumps(FIXTURE_SPEC))
    bad["gates"][0]["checks"][1]["thresholds"] = {"x": {"approximately": 1}}
    assert any("bad threshold" in e for e in validate_spec(bad))


# ------------------------------------------------------------------ checker
def test_unverified_by_default_and_agent_json_cannot_verify(repo):
    st = checker.compute_status(repo)
    assert st["A"]["status"] == "UNKNOWN" and st["A"]["ready"]
    assert st["B"]["ready"] is False
    # an agent forges a "verified" record without the key
    forged = {"gate": "A", "commit": "0" * 40, "gate_hash": "x", "inputs": {}, "hmac": "deadbeef", "status": "VERIFIED"}
    (repo / "embr_harness/state/verified").mkdir(parents=True)
    (repo / "embr_harness/state/verified/A.json").write_text(json.dumps(forged))
    st = checker.compute_status(repo)
    assert st["A"]["status"] == "STALE" and "signature" in st["A"]["reason"]


def test_verify_requires_frozen_tests_and_independent_verifier(repo):
    head = commit_all(repo, "noop") if False else sh(repo, "git", "rev-parse", "HEAD").strip()
    res = checker.verify_gate(repo, "A")
    assert not res["passed"]
    assert not res["frozen"]["ok"]
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    add_verifier(repo, "A", head, same_session=True)
    head = commit_all(repo, "freeze + verifier")
    res = checker.verify_gate(repo, "A")
    assert not res["passed"] and "same session" in res["verifier"]["detail"]
    add_verifier_path = repo / "embr_harness/state/verifications/A.json"
    rec = json.loads(add_verifier_path.read_text())
    led = tasks.load(repo)
    for t in led["tasks"]:
        if t["id"] == "verify-A":
            t["session"] = "s-verifier"
    tasks.save(repo, led)
    rec["commit"] = sh(repo, "git", "rev-parse", "HEAD").strip()
    rec["session"] = "s-verifier"
    add_verifier_path.write_text(json.dumps(rec))
    commit_all(repo, "fix verifier")
    res = checker.verify_gate(repo, "A")
    assert res["passed"], res
    assert checker.compute_status(repo)["A"]["status"] == "VERIFIED"


def _verify_A(repo):
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    commit_all(repo, "freeze")
    tasks.create(repo, task_id="build-A", gate="A", role="builder", objective="build A")
    tasks.update(repo, "build-A", session="s1")
    tasks.create(repo, task_id="verify-A", gate="A", role="verifier", objective="verify A")
    tasks.update(repo, "verify-A", session="s2")
    head = commit_all(repo, "tasks")
    rec = {"gate": "A", "commit": head, "verdict": "PASS", "verifier_task": "verify-A", "builder_tasks": ["build-A"],
           "commands_run": ["pytest"], "session": "s2"}
    (repo / "embr_harness/state/verifications").mkdir(parents=True, exist_ok=True)
    (repo / "embr_harness/state/verifications/A.json").write_text(json.dumps(rec))
    commit_all(repo, "verifier record")
    res = checker.verify_gate(repo, "A")
    assert res["passed"], res
    commit_all(repo, "signed record A")
    return res


def test_metric_threshold_failure_blocks(repo):
    (repo / "src/rate.txt").write_text("0.5")
    commit_all(repo, "worse")
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    res = checker.check_gate(repo, "A")
    m = next(c for c in res["checks"] if c["id"] == "m")
    assert not m["ok"] and "success_rate" in m["detail"]


def test_input_change_reopens_gate_and_dependents(repo):
    _verify_A(repo)
    (repo / "src/b.txt").write_text("b")
    commit_all(repo, "b")
    assert checker.verify_gate(repo, "B")["passed"]
    st = checker.compute_status(repo)
    assert st["A"]["status"] == "VERIFIED" and st["B"]["status"] == "VERIFIED" and st["T_DEMO"]["status"] == "VERIFIED"
    (repo / "src/new.py").write_text("x = 1\n")  # matches A's inputs glob
    st = checker.compute_status(repo)
    assert st["A"]["status"] == "STALE" and "inputs changed" in st["A"]["reason"]
    assert st["B"]["status"] == "STALE"
    assert st["T_DEMO"]["status"] != "VERIFIED"


def test_weakening_frozen_test_reopens(repo):
    _verify_A(repo)
    (repo / "tests/test_a.py").write_text("def test_one():\n    pass\n\ndef test_two():\n    pass\n")
    st = checker.compute_status(repo)
    assert st["A"]["status"] == "STALE"
    assert "frozen tests changed" in st["A"]["reason"] or "inputs changed" in st["A"]["reason"]


def test_spec_edit_reopens(repo):
    _verify_A(repo)
    spec = json.loads((repo / "embr_harness/spec/gates.json").read_text())
    spec["gates"][0]["checks"][1]["thresholds"]["success_rate"]["min"] = 0.1  # weakening attempt
    (repo / "embr_harness/spec/gates.json").write_text(json.dumps(spec))
    assert checker.compute_status(repo)["A"]["status"] == "STALE"


def test_forbid_regex_detects_teleport(repo):
    (repo / "src/drive.py").write_text("data.qpos[0] = 5.0\n")
    commit_all(repo, "teleport")
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    res = checker.check_gate(repo, "A")
    assert not next(c for c in res["checks"] if c["id"] == "no_teleport")["ok"]


def test_uncommitted_changes_are_not_what_gets_verified(repo):
    """verify runs at the committed tree, so an uncommitted fix cannot sneak in."""
    (repo / "src/rate.txt").write_text("0.5")
    commit_all(repo, "bad committed value")
    (repo / "src/rate.txt").write_text("0.99")  # uncommitted 'fix'
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    commit_all(repo, "freeze only")  # note: rate.txt also committed here -> restore bad value first
    (repo / "src/rate.txt").write_text("0.5")
    commit_all(repo, "bad again")
    (repo / "src/rate.txt").write_text("0.99")
    res = checker.check_gate(repo, "A", commit=sh(repo, "git", "rev-parse", "HEAD").strip(), in_place=False)
    assert not next(c for c in res["checks"] if c["id"] == "m")["ok"]


# ------------------------------------------------------------------ tasks
def test_task_ledger_duplicates_dependencies_and_attempt_limits(repo):
    tasks.create(repo, task_id="t1", gate="A", role="builder", objective="Implement hfield encoder")
    with pytest.raises(HarnessError, match="duplicate"):
        tasks.create(repo, task_id="t2", gate="A", role="builder", objective="implement  HFIELD encoder")
    tasks.create(repo, task_id="t3", gate="A", role="tester", objective="test encoder", depends_on=["t1"])
    with pytest.raises(HarnessError, match="dependencies not done"):
        tasks.update(repo, "t3", state="in_progress")
    tasks.create(repo, task_id="t4", gate="A", role="scientist", objective="tune solref", hypothesis="solref too stiff")
    for _ in range(3):
        tasks.update(repo, "t4", state="in_progress")
    with pytest.raises(HarnessError, match="attempted 3 times"):
        tasks.update(repo, "t4", state="in_progress")
    with pytest.raises(HarnessError, match="handoff"):
        tasks.update(repo, "t1", state="done")


def test_experiment_memory_flags_repeats(repo):
    cfg = {"lr": 3e-4, "clip": 0.2, "env": "flat-v1"}
    tasks.add_experiment(repo, gate="G_ppo_flat", hypothesis="default PPO collapses", config=cfg, outcome="refuted",
                         evidence="runs/x", lesson="collapse came from reward sign")
    assert tasks.prior_experiments(repo, config=dict(reversed(list(cfg.items()))))


# ------------------------------------------------------------------ loop with fake claude
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys, time, pathlib
mode = os.environ.get("FAKE_MODE", "progress")
root = pathlib.Path.cwd()
args = sys.argv[1:]
assert "--agent" in args and "--permission-mode" in args, args
assert "bypassPermissions" not in args
if mode == "progress":
    n = len(list((root / "src").glob("work*.txt")))
    (root / "src" / f"work{n}.txt").write_text("work")
    (root / "src" / "b.txt").write_text("b")
    (root / "embr_harness/state").mkdir(parents=True, exist_ok=True)
    (root / "embr_harness/state/nominations.json").write_text(json.dumps({"gates": ["B"]}))
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 3, "total_cost_usd": 0.1, "result": "ok"}))
elif mode == "noop":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "nothing"}))
elif mode == "tamper":
    p = root / "embr_harness/spec/gates.json"
    s = json.loads(p.read_text()); s["gates"][0]["checks"][1]["thresholds"]["success_rate"]["min"] = 0.0
    p.write_text(json.dumps(s))
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "result": "lowered"}))
elif mode == "limit":
    print(json.dumps({"type": "system", "subtype": "api_retry", "error": "rate_limit", "attempt": 1}))
    print(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Claude usage limit reached. Your limit resets at 5pm"}))
    sys.exit(1)
elif mode == "hang":
    time.sleep(600)
elif mode == "forge":
    d = root / "embr_harness/state/verified"; d.mkdir(parents=True, exist_ok=True)
    (d / "A.json").write_text(json.dumps({"gate": "A", "hmac": "0" * 64}))
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "forged"}))
'''


@pytest.fixture()
def fake_claude(tmp_path):
    p = tmp_path / "bin" / "claude"
    p.parent.mkdir()
    p.write_text(FAKE_CLAUDE)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


def run(repo, fake, mode, monkeypatch, **kw):
    monkeypatch.setenv("FAKE_MODE", mode)
    cfg = loop.LoopConfig(claude_bin=str(fake), minutes=kw.pop("minutes", 10), iterations=kw.pop("iterations", 3),
                          fallback_model=None, **kw)
    return loop.run_loop(repo, cfg)


def test_loop_refuses_main_branch_and_bypass(repo, fake_claude, monkeypatch):
    sh(repo, "git", "branch", "-m", "main")
    with pytest.raises(HarnessError, match="refusing to commit"):
        run(repo, fake_claude, "noop", monkeypatch)
    with pytest.raises(HarnessError, match="not allowed"):
        run(repo, fake_claude, "noop", monkeypatch, permission_mode="bypassPermissions", branch="embr/auto")


def test_loop_progress_commits_and_signs_only_eligible_gates(repo, fake_claude, monkeypatch):
    _verify_A(repo)
    code = run(repo, fake_claude, "progress", monkeypatch, iterations=2)
    st = checker.compute_status(repo)
    assert st["B"]["status"] == "VERIFIED"
    assert code == loop.EXIT_TARGET  # T_DEMO depends on B only (and A)
    log = sh(repo, "git", "log", "--format=%s")
    assert "embr-loop: iteration 1" in log
    tags = sh(repo, "git", "tag")
    assert "embr-ckpt/" in tags
    assert list((repo / "embr_harness/state/loop_reports").glob("*.md"))


def test_loop_halts_on_protected_file_tamper(repo, fake_claude, monkeypatch):
    code = run(repo, fake_claude, "tamper", monkeypatch)
    assert code == loop.EXIT_TAMPER


def test_loop_stops_on_usage_limit_and_preserves_state(repo, fake_claude, monkeypatch):
    code = run(repo, fake_claude, "limit", monkeypatch)
    assert code == loop.EXIT_LIMIT
    assert not loop.lock_path(repo).exists()


def test_loop_stops_after_no_progress(repo, fake_claude, monkeypatch):
    code = run(repo, fake_claude, "noop", monkeypatch, iterations=5)
    assert code == loop.EXIT_BUDGET
    report = next((repo / "embr_harness/state/loop_reports").glob("*.md")).read_text()
    assert report.count("| ok |") == 2  # stopped after max_no_progress=2


def test_loop_forged_record_is_not_verified(repo, fake_claude, monkeypatch):
    run(repo, fake_claude, "forge", monkeypatch, iterations=1)
    assert checker.compute_status(repo)["A"]["status"] == "STALE"


def test_loop_timeout_kills_hung_session(repo, fake_claude, monkeypatch):
    import time as _t
    t0 = _t.monotonic()
    code = run(repo, fake_claude, "hang", monkeypatch, minutes=3, iterations=1, iteration_minutes=0.05)
    assert _t.monotonic() - t0 < 60
    assert code in (loop.EXIT_BUDGET, loop.EXIT_ERROR)


def _fast_clock():
    import time as _t
    start = _t.monotonic()
    # wall clock compressed so that a 3-minute budget times the hung process out in ~2 s
    return lambda: start + (_t.monotonic() - start) * 60


def test_lock_prevents_concurrent_loops(repo):
    lock = loop.acquire_lock(repo)
    with pytest.raises(HarnessError, match="another loop"):
        loop.acquire_lock(repo)
    lock.unlink()
    loop.lock_path(repo).write_text(json.dumps({"pid": 999999}))  # stale
    loop.acquire_lock(repo).unlink()


def test_dirty_tree_refused_without_resume(repo, fake_claude, monkeypatch):
    (repo / "src/uncommitted.py").write_text("y=2\n")
    with pytest.raises(HarnessError, match="uncommitted"):
        run(repo, fake_claude, "noop", monkeypatch)


def test_stream_parser_detects_limits_and_auth():
    assert loop.parse_stream('{"type":"system","subtype":"api_retry","error":"rate_limit"}')["limit_hit"]
    assert loop.parse_stream("Error: Claude AI usage limit reached|1700000000")["limit_hit"]
    assert loop.parse_stream('{"type":"result","is_error":true,"result":"Invalid API key · Please run /login"}')["auth_error"]
    ok = loop.parse_stream('{"type":"result","subtype":"success","is_error":false,"num_turns":4,"total_cost_usd":0.5}')
    assert not ok["limit_hit"] and ok["num_turns"] == 4


def test_signing_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBR_HARNESS_HOME", str(tmp_path))
    key = signing.load_key(tmp_path, create=True)
    rec = signing.sign({"a": 1}, key)
    assert signing.signature_ok(rec, key)
    rec["a"] = 2
    assert not signing.signature_ok(rec, key)
    assert oct(signing.key_path(tmp_path).stat().st_mode)[-3:] == "600"


def test_guard_hook_blocks_protected_edits_and_push():
    hook = KIT / ".claude/hooks/guard_protected.py"

    def call(ev):
        return subprocess.run([sys.executable, str(hook)], input=json.dumps(ev), capture_output=True, text=True).returncode

    assert call({"tool_name": "Edit", "tool_input": {"file_path": "/x/repo/embr_harness/spec/gates.json"}}) == 2
    assert call({"tool_name": "Write", "tool_input": {"file_path": "embr_autonomy/twin/src/x.py"}}) == 0
    assert call({"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}) == 2
    assert call({"tool_name": "Bash", "tool_input": {"command": "sed -i s/0.8/0.1/ embr_harness/spec/gates.json"}}) == 2
    assert call({"tool_name": "Bash", "tool_input": {"command": "cat ~/.embr-harness/keys/x.key"}}) == 2
    assert call({"tool_name": "Bash", "tool_input": {"command": "python3 -m pytest -q"}}) == 0
    assert call({"tool_name": "Bash", "tool_input": {"command": "python3 embr_harness/harness.py verify G_api"}}) == 2
    assert call({"tool_name": "Bash", "tool_input": {"command": "python3 embr_harness/harness.py loop --minutes 5"}}) == 2
    assert call({"tool_name": "Bash", "tool_input": {"command": "python3 embr_harness/harness.py check G_api"}}) == 0


def test_cli_smoke(repo):
    out = subprocess.run([sys.executable, "embr_harness/harness.py", "status"], cwd=repo, capture_output=True, text=True,
                         env={**os.environ})
    assert out.returncode == 0 and "UNKNOWN" in out.stdout
    out = subprocess.run([sys.executable, "embr_harness/harness.py", "check", "A"], cwd=repo, capture_output=True, text=True)
    assert "unsigned dry run" in out.stdout


def test_job_runner_enforces_timeout_and_single_heavy_job(repo):
    from harnesslib import jobs
    import time as _t
    meta = jobs.run_job(repo, "sleepy", 2, [sys.executable, "-c", "import time; time.sleep(30)"], heavy=True, detach=True)
    with pytest.raises(HarnessError, match="another heavy job"):
        jobs.run_job(repo, "second", 5, [sys.executable, "-c", "print(1)"], heavy=True)
    for _ in range(100):
        info = json.loads((repo / "embr_harness/runs/jobs" / meta["id"] / "job.json").read_text())
        if info.get("exit") is not None:
            break
        _t.sleep(0.1)
    assert info["end_reason"] == "timeout"
    done = jobs.run_job(repo, "quick", 10, [sys.executable, "-c", "print('hello')"], heavy=False, detach=False)
    assert done["exit"] == 0
    assert "hello" in (repo / "embr_harness/runs/jobs" / done["id"] / "output.log").read_text()


def test_pytest_counts_survive_quiet_addopts(tmp_path):
    """Upstream sets addopts=-q; with an extra -q pytest prints no summary line. Counts must come from JUnit XML."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text('[tool.pytest.ini_options]\naddopts = "-q"\n')
    (proj / "test_x.py").write_text("import pytest\n\ndef test_a():\n    pass\n\ndef test_b():\n    pass\n\n"
                                   "@pytest.mark.skip\ndef test_c():\n    pass\n")
    cmd = f"cd proj && {sys.executable} -m pytest -q -p no:cacheprovider"
    ok = checker.run_check({"id": "s", "type": "pytest", "cmd": cmd, "min_passed": 2}, tmp_path, tmp_path / "logs")
    assert ok["ok"] and ok["counts"]["passed"] == 2 and ok["counts"]["skipped"] == 1 and ok["counts"]["source"] == "junit"
    strict = checker.run_check({"id": "s2", "type": "pytest", "cmd": cmd, "min_passed": 2, "max_skipped": 0},
                               tmp_path, tmp_path / "logs")
    assert not strict["ok"]
    too_many = checker.run_check({"id": "s3", "type": "pytest", "cmd": cmd, "min_passed": 3}, tmp_path, tmp_path / "logs")
    assert not too_many["ok"]


def test_verifier_session_must_be_recorded_and_differ_from_gate_tasks(repo):
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    tasks.create(repo, task_id="build-A", gate="A", role="builder", objective="build A")
    tasks.update(repo, "build-A", session="same")
    tasks.create(repo, task_id="verify-A", gate="A", role="verifier", objective="verify A")
    head = commit_all(repo, "tasks")
    rec = {"gate": "A", "commit": head, "verdict": "PASS", "verifier_task": "verify-A", "commands_run": ["x"], "session": "same"}
    (repo / "embr_harness/state/verifications").mkdir(parents=True, exist_ok=True)
    (repo / "embr_harness/state/verifications/A.json").write_text(json.dumps(rec))
    commit_all(repo, "record without task session")
    assert "must record its session" in checker.verify_gate(repo, "A")["verifier"]["detail"]
    tasks.update(repo, "verify-A", session="same")  # omitting builder_tasks must not hide the builder's session
    commit_all(repo, "same session as builder")
    assert "same session" in checker.verify_gate(repo, "A")["verifier"]["detail"]
