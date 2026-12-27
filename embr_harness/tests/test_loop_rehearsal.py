"""The whole headless loop on the real rover code, with a scripted stand-in for the Claude session.

Runs only where the harness is installed in an EMBR-AutoBot checkout (HEAD must contain the install). It works on a
throwaway clone with a throwaway signing key, so nothing it signs can reach the real repository.
"""
import json
import subprocess
import sys

import pytest

from test_harness import KIT, sh
from harnesslib import checker, loop

ROVER = KIT / "embr_autonomy/simulation/mujoco"
SESSION = f"""#!{sys.executable}
import json, pathlib, subprocess, sys
subprocess.run([sys.executable, "embr_harness/harness.py", "freeze-tests", "R1_rover_baseline",
                "--reason", "rehearsal of the headless loop"], check=True, stdout=subprocess.DEVNULL)
pathlib.Path("embr_harness/state/nominations.json").write_text(json.dumps({{"gates": ["R1_rover_baseline"]}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "ok"}}))
"""


@pytest.mark.skipif(not ROVER.is_dir(), reason="needs the harness installed in a rover checkout")
def test_headless_loop_runs_the_real_r1_checks_and_signs_nothing_unearned(tmp_path, monkeypatch):
    pytest.importorskip("mujoco")
    monkeypatch.setenv("EMBR_HARNESS_HOME", str(tmp_path / "keys"))
    monkeypatch.setenv("EMBR_PYTHON", sys.executable)
    subprocess.run(["git", "clone", "-q", str(KIT), str(tmp_path / "rover")], check=True)
    rover = tmp_path / "rover"
    claude = tmp_path / "claude"
    claude.write_text(SESSION)
    claude.chmod(0o755)

    code = loop.run_loop(rover, loop.LoopConfig(claude_bin=str(claude), branch="embr/rehearsal", iterations=1, minutes=60))

    assert code == loop.EXIT_BUDGET
    result = json.loads(next((rover / "embr_harness/runs/loop").glob("*/verify-01-R1_rover_baseline.json")).read_text())
    assert {c["id"]: c["ok"] for c in result["checks"]} == {"upstream_suite": True, "acceptance_tests": True, "metrics": True}, result
    assert result["frozen"]["ok"] and result["inputs_found"]["ok"]
    # every measurement passes, yet R1 stays unsigned: R0 is open and no independent verifier has looked
    assert not result["passed"] and result["deps_unverified"] == ["R0_source_recovery"] and not result["verifier"]["ok"]
    assert checker.compute_status(rover)["R1_rover_baseline"]["status"] != "VERIFIED"
    assert "Nominated but not verified" in next((rover / "embr_harness/state/loop_reports").glob("*.md")).read_text()
    assert sh(rover, "git", "status", "--porcelain").split() in ([], ["??", next(iter(
        p.relative_to(rover).as_posix() for p in (rover / "embr_harness/state/loop_reports").glob("*.md")))])
