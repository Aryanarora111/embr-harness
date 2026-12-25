"""A check must fail when it had nothing to look at, and the loop must not count an empty or altered run as success."""
import copy
import json
import subprocess
import sys

import pytest

from test_harness import (FIXTURE_SPEC, KIT, _verify_A, commit_all, fake_claude, repo, run, sh)  # noqa: F401
from harnesslib import checker, loop, tasks
from harnesslib.common import glob_match, load_json
from harnesslib.spec import validate_spec

SHA = "b5c751fd94420957d58d67257eaeb34b9c277340"
AUDIT = {"id": "audit", "type": "files", "paths": ["a.json"],
         "json_keys": ["upstream_main_sha", "local_checkout", "access_failures"], "may_be_empty": ["access_failures"],
         "json_types": {"access_failures": "array"}, "json_patterns": {"upstream_main_sha": "[0-9a-f]{40}"}}
GOOD = {"upstream_main_sha": SHA, "local_checkout": {"path": "x"}, "access_failures": []}
METRICS = {"id": "m", "type": "metrics", "metrics_file": "m.json", "thresholds": {"v": {"min": 1}}}


def check(c, work):
    return checker.run_check(c, work, work / "logs")


# ------------------------------------------------------------------ single checks
def test_truthful_empty_list_is_accepted_where_declared(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps(GOOD))
    assert check(AUDIT, tmp_path)["ok"]


@pytest.mark.parametrize("change,why", [
    ({"access_failures": "none"}, "not of type array"), ({"access_failures": None}, "is empty"),
    ({"local_checkout": None}, "is empty"), ({"local_checkout": {}}, "is empty"),
    ({"upstream_main_sha": "b5c751f"}, "does not match"), ({"upstream_main_sha": ""}, "is empty")])
def test_wrong_json_values_are_rejected(tmp_path, change, why):
    (tmp_path / "a.json").write_text(json.dumps({**GOOD, **change}))
    r = check(AUDIT, tmp_path)
    assert not r["ok"] and why in r["detail"]


def test_missing_key_and_empty_file_are_rejected(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({k: v for k, v in GOOD.items() if k != "access_failures"}))
    assert "is missing" in check(AUDIT, tmp_path)["detail"]
    (tmp_path / "run.log").touch()
    r = check({"id": "log", "type": "files", "paths": ["run.log"]}, tmp_path)
    assert not r["ok"] and "empty=['run.log']" in r["detail"]


def test_forbid_regex_needs_a_file_to_read(tmp_path):
    c = {"id": "x", "type": "forbid_regex", "glob": "src/**/*.py", "pattern": "qpos", "allow_files": ["src/reset.py"]}
    assert not check(c, tmp_path)["ok"]
    (tmp_path / "src").mkdir()
    (tmp_path / "src/reset.py").write_text("qpos\n")
    assert "nothing to check" in check(c, tmp_path)["detail"]  # only exempt files
    (tmp_path / "src/drive.py").write_text("x = 1\n")
    assert check(c, tmp_path)["ok"]


def test_metrics_must_be_produced_by_the_command(tmp_path):
    f = tmp_path / "m.json"
    f.write_text('{"v": 1}')
    for cmd in ("test -f m.json", "true"):
        assert not check({**METRICS, "cmd": cmd}, tmp_path)["ok"]
        assert f.read_text() == '{"v": 1}'  # the recorded evidence is put back
    assert check({**METRICS, "cmd": "echo '{\"v\": 2}' > m.json"}, tmp_path)["ok"]
    assert f.read_text() == '{"v": 1}'
    assert not list(tmp_path.glob("*.before-check*"))


def test_pytest_needs_a_real_report(tmp_path):
    c = {"id": "t", "type": "pytest", "cmd": "echo 200 passed; true", "min_passed": 2}
    r = check(c, tmp_path)
    assert not r["ok"] and "no JUnit report" in r["detail"]


def test_failure_inside_a_pipe_and_caller_pytest_options(tmp_path, monkeypatch):
    assert not check({"id": "c", "type": "command", "cmd": "false | cat"}, tmp_path)["ok"]
    (tmp_path / "test_x.py").write_text("def test_a():\n    pass\n\ndef test_b():\n    assert False\n")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--deselect test_x.py::test_b")
    c = {"id": "t", "type": "pytest", "cmd": f"{sys.executable} -m pytest -q test_x.py", "min_passed": 1}
    assert not check(c, tmp_path)["ok"]


# ------------------------------------------------------------------ gate definitions
def _spec_errors(edit):
    s = copy.deepcopy(FIXTURE_SPEC)
    edit(s["gates"])
    return validate_spec(s)


@pytest.mark.parametrize("edit", [
    lambda g: g[0]["checks"][0].update(min_passed=0),
    lambda g: g[0]["checks"][1]["thresholds"].update(success_rate={"eq": None}),
    lambda g: g[0]["checks"][2].update(type="require_regex", min_matches=0),
    lambda g: g[0]["checks"][2].update(pattern="("),
    lambda g: g[1].pop("inputs"),
    lambda g: g[2].update(depends_on=[]),
    lambda g: g[2].update(checks=[{"id": "f", "type": "files", "paths": ["x"]}]),
    lambda g: g[1]["checks"][0].update(json_keys=["a"], json_types={"b": "array"}),
])
def test_definitions_that_cannot_fail_are_refused(edit):
    assert validate_spec(FIXTURE_SPEC) == []
    assert _spec_errors(edit)


def test_no_real_gate_only_looks_for_an_existing_metrics_file():
    spec = json.loads((KIT / "embr_harness/spec/gates.json").read_text())
    cmds = [c["cmd"] for g in spec["gates"] for c in g["checks"] if c["type"] == "metrics"]
    assert cmds and all("-m embr_twin.checks." in c for c in cmds)


@pytest.mark.parametrize("path,pattern,want", [
    ("src/a.py", "src/**/*.py", True), ("src/x/y/a.py", "src/**/*.py", True), ("src/x/a.py", "src/*.py", False),
    ("src/a.pyc", "src/*.py", False), ("b/d/e.stl", "b/**/*", True), ("w/a.tsx", "w/**/*.ts*", True)])
def test_glob_match_agrees_with_path_glob(tmp_path, path, pattern, want):
    f = tmp_path / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    assert glob_match(path, pattern) is want is (f in set(tmp_path.glob(pattern)))


# ------------------------------------------------------------------ whole gates
def test_inputs_that_match_nothing_block_the_gate(repo):
    r = checker.check_gate(repo, "B")
    assert not r["checks_ok"] and "src/b.txt" in r["inputs_found"]["detail"]


def test_change_after_the_verifier_looked_is_noticed(repo):
    """`src/**/*.py` includes src/new.py, also when comparing against the verifier's commit."""
    spec = json.loads((repo / "embr_harness/spec/gates.json").read_text())
    spec["gates"][0]["inputs"] = ["src/**/*.py"]
    (repo / "embr_harness/spec/gates.json").write_text(json.dumps(spec))
    commit_all(repo, "recursive inputs")
    _verify_A(repo)
    (repo / "src/new.py").write_text("x = 1\n")
    commit_all(repo, "change after review")
    r = checker.verify_gate(repo, "A")
    assert not r["passed"] and "src/new.py" in r["verifier"]["detail"]


# ------------------------------------------------------------------ loop
FAKE = """#!/usr/bin/env python3
import json, pathlib, subprocess, sys
ok = lambda: print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "ok"}}))
root = pathlib.Path.cwd()
{body}
"""


def script(fake, body):
    fake.write_text(FAKE.format(body=body))


def report(repo):
    return next((repo / "embr_harness/state/loop_reports").glob("*.md")).read_text()


def test_loop_halts_when_frozen_tests_are_refrozen(repo, fake_claude, monkeypatch):
    checker.freeze_tests(repo, "A", "initial acceptance tests for fixture gate A")
    commit_all(repo, "freeze")
    script(fake_claude, """
(root / "tests/test_a.py").write_text("def test_one():\\n    pass\\n\\ndef test_two():\\n    pass\\n")
subprocess.run([sys.executable, "embr_harness/harness.py", "freeze-tests", "A", "--reason", "weaker tests to pass"], check=True)
ok()""")
    assert run(repo, fake_claude, "x", monkeypatch) == loop.EXIT_TAMPER
    assert "RE-FROZEN: A" in report(repo)


def test_loop_allows_a_first_freeze(repo, fake_claude, monkeypatch):
    script(fake_claude, """
subprocess.run([sys.executable, "embr_harness/harness.py", "freeze-tests", "A", "--reason", "first acceptance tests"], check=True)
ok()""")
    assert run(repo, fake_claude, "x", monkeypatch, iterations=1) == loop.EXIT_BUDGET
    assert load_json(repo / "embr_harness/spec/frozen_tests.lock.json")["A"]["files"]


def test_loop_treats_a_session_without_result_as_failed(repo, fake_claude, monkeypatch):
    script(fake_claude, "print('hello')")
    assert run(repo, fake_claude, "x", monkeypatch, iterations=5) == loop.EXIT_ERROR
    assert "no result event" in report(repo)


def test_signed_out_message_of_the_real_cli_is_an_auth_error():  # text from Claude Code 2.1.358
    line = json.dumps({"type": "result", "subtype": "success", "is_error": True,
                       "result": "Authentication error · Claude Code isn't signed in inside this container"})
    assert loop.parse_stream(line)["auth_error"]


def test_rewriting_notes_is_not_progress_but_committed_work_is(repo):
    before = sh(repo, "git", "rev-parse", "HEAD").strip()
    (repo / "embr_harness/state").mkdir(exist_ok=True)
    (repo / "embr_harness/state/NEXT_PROMPT_CONTEXT.md").write_text("still thinking\n")
    notes = commit_all(repo, "notes")
    assert not loop.made_progress(repo, before, notes)
    tasks.create(repo, task_id="t", gate="A", role="builder", objective="something new")
    ledger = commit_all(repo, "ledger")
    assert loop.made_progress(repo, notes, ledger)
    (repo / "src/b.txt").write_text("b")
    assert loop.made_progress(repo, ledger, commit_all(repo, "code"))


def test_report_says_why_a_nominated_gate_was_not_signed(repo, fake_claude, monkeypatch):
    script(fake_claude, """
(root / "embr_harness/state").mkdir(exist_ok=True)
(root / "embr_harness/state/nominations.json").write_text(json.dumps({"gates": ["A", "NOPE"]}))
ok()""".replace("{", "{{").replace("}", "}}").format())
    run(repo, fake_claude, "x", monkeypatch, iterations=1)
    text = report(repo)
    assert "Nominated but not verified" in text and "not frozen" in text and "`NOPE`: unknown gate" in text
