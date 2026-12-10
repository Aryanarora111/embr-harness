"""Installer safety and JSON-schema conformance of shipped seeds/examples."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2]
SCHEMAS = KIT / "embr_harness" / "spec" / "schemas"


needs_kit = pytest.mark.skipif(not (KIT / "install_v5.py").exists(),
                               reason="installer tests run only from the V5 kit folder, not an installed repo")


def _repo(tmp: Path, branch: str = "work") -> Path:
    r = tmp / "repo"
    r.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=r, check=True)
    (r / "README.md").write_text("x\n")
    subprocess.run(["git", "add", "-A"], cwd=r, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=r, check=True)
    if branch != "main":
        subprocess.run(["git", "switch", "-qc", branch], cwd=r, check=True)
    return r


def _install(repo: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(KIT / "install_v5.py"), "--repo", str(repo), *extra],
                          capture_output=True, text=True)


@needs_kit
def test_dry_run_copies_nothing(tmp_path):
    r = _repo(tmp_path)
    res = _install(r)
    assert res.returncode == 0, res.stderr
    assert "Dry run" in res.stdout and not (r / "embr_harness").exists()


@needs_kit
def test_refuses_main(tmp_path):
    r = _repo(tmp_path, branch="main")
    res = _install(r, "--apply")
    assert res.returncode == 2 and "work branch" in res.stderr


@needs_kit
def test_apply_installs_then_idempotent(tmp_path):
    r = _repo(tmp_path)
    res = _install(r, "--apply")
    assert res.returncode == 0, res.stdout + res.stderr
    assert (r / "embr_harness" / "harness.py").is_file() and (r / ".claude" / "agents" / "embr-chief.md").is_file()
    assert (r / "CLAUDE.md").read_text().rstrip().endswith("@embr_harness/CONSTITUTION.md")
    assert "embr_harness/runs/" in (r / ".gitignore").read_text()
    assert not (r / "install_v5.py").exists()
    again = _install(r, "--apply")
    assert again.returncode == 0 and "\n0 new," in again.stdout
    assert (r / ".gitignore").read_text().count("embr_harness/runs/") == 1
    v = subprocess.run([sys.executable, "embr_harness/harness.py", "validate"], cwd=r, capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr


@needs_kit
def test_existing_claude_md_and_settings_kept(tmp_path):
    r = _repo(tmp_path)
    (r / "CLAUDE.md").write_text("# team rules\n")
    (r / ".claude").mkdir()
    (r / ".claude" / "settings.json").write_text("{}\n")
    res = _install(r, "--apply", "--merge-claude-md")
    assert res.returncode == 0, res.stdout
    text = (r / "CLAUDE.md").read_text()
    assert text.startswith("# team rules") and text.count("@embr_harness/CLAUDE_EMBR.md") == 1
    side = (r / "embr_harness" / "CLAUDE_EMBR.md").read_text()
    assert "@CONSTITUTION.md" in side and "@embr_harness/CONSTITUTION.md" not in side
    assert (r / ".claude" / "settings.json").read_text() == "{}\n"
    assert (r / ".claude" / "settings.embr-proposed.json").is_file()
    _install(r, "--apply", "--merge-claude-md")
    assert (r / "CLAUDE.md").read_text().count("@embr_harness/CLAUDE_EMBR.md") == 1


@needs_kit
def test_conflict_blocks_all_copies(tmp_path):
    r = _repo(tmp_path)
    (r / "embr_harness").mkdir()
    (r / "embr_harness" / "harness.py").write_text("# someone else's file\n")
    res = _install(r, "--apply")
    assert res.returncode == 1 and "CONFLICT: embr_harness/harness.py" in res.stdout
    assert not (r / ".claude").exists()


jsonschema = pytest.importorskip("jsonschema")


def _validate(schema_name: str, instance) -> None:
    schema = json.loads((SCHEMAS / schema_name).read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(instance, schema)


def test_schemas_are_valid():
    for p in SCHEMAS.glob("*.json"):
        jsonschema.Draft202012Validator.check_schema(json.loads(p.read_text()))


def test_registry_seed_conforms():
    _validate("parameter_registry.schema.json", json.loads((KIT / "embr_harness/spec/parameter_registry.seed.json").read_text()))


def test_audit_seed_and_verification_example_conform():
    _validate("pr_source_audit.schema.json",
              json.loads((KIT / "embr_harness/evidence/R0_source_recovery/pr_source_audit.cloud_seed.json").read_text()))
    _validate("verification_record.schema.json",
              json.loads((KIT / "embr_harness/prompts/VERIFICATION_RECORD.example.json").read_text()))


def test_value_envelope_rejects_number_for_unknown():
    _validate("value_envelope.schema.json", {"value": None, "unit": "Wh", "provenance": "UNKNOWN", "source": "registry:battery.capacity"})
    with pytest.raises(jsonschema.ValidationError):
        _validate("value_envelope.schema.json", {"value": 87, "unit": "%", "provenance": "UNKNOWN", "source": "made-up"})
