"""Task ledger (embr_harness/state/tasks.json) and failed-experiment memory.

The ledger is the shared task board. The chief creates tasks; workers claim and
update them via this CLI so state changes are validated and duplicate work is
refused. The ledger never decides VERIFIED status; only signed records do.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .common import EXPERIMENTS_FILE, TASKS_FILE, HarnessError, check_id, load_json, utc_now, write_json_atomic

ROLES = {"chief", "researcher", "scientist", "builder", "tester", "verifier", "curator"}
TASK_STATES = {"open", "in_progress", "partial", "failed", "blocked", "done", "cancelled"}
TERMINAL = {"done", "cancelled"}
GATE_STATUS_FROM_TASK = {"in_progress": "IN_PROGRESS", "partial": "PARTIAL", "failed": "FAILED",
                         "blocked": "BLOCKED", "open": "NOT_STARTED", "done": "PARTIAL"}
MAX_ATTEMPTS_PER_HYPOTHESIS = 3


def load(root: Path) -> dict:
    data = load_json(root / TASKS_FILE, default={"schema_version": 1, "tasks": []})
    if not isinstance(data.get("tasks"), list):
        raise HarnessError("tasks.json: tasks must be a list")
    return data


def save(root: Path, data: dict) -> None:
    write_json_atomic(root / TASKS_FILE, data)


def find(ledger: dict, task_id: str | None) -> dict | None:
    return next((t for t in ledger["tasks"] if t.get("id") == task_id), None)


def objective_key(gate: str, role: str, objective: str) -> str:
    norm = " ".join(objective.lower().split())
    return hashlib.sha256(f"{gate}|{role}|{norm}".encode()).hexdigest()[:16]


def create(root: Path, *, task_id: str, gate: str, role: str, objective: str, depends_on: list[str] | None = None,
           allowed_paths: list[str] | None = None, forbidden_paths: list[str] | None = None,
           acceptance: list[str] | None = None, budget_minutes: int = 45, hypothesis: str | None = None) -> dict:
    check_id(task_id, "task id")
    if role not in ROLES:
        raise HarnessError(f"role must be one of {sorted(ROLES)}")
    if not objective.strip():
        raise HarnessError("objective required")
    ledger = load(root)
    if find(ledger, task_id):
        raise HarnessError(f"task {task_id} already exists")
    key = objective_key(gate, role, objective)
    dup = next((t for t in ledger["tasks"] if t.get("objective_key") == key and t.get("state") not in TERMINAL | {"failed"}), None)
    if dup:
        raise HarnessError(f"duplicate of open task {dup['id']} (same gate/role/objective)")
    for d in depends_on or []:
        if not find(ledger, d):
            raise HarnessError(f"unknown dependency task {d}")
    task = {
        "id": task_id, "gate": gate, "role": role, "objective": objective.strip(), "objective_key": key,
        "depends_on": depends_on or [], "allowed_paths": allowed_paths or [], "forbidden_paths": forbidden_paths or [],
        "acceptance": acceptance or [], "budget_minutes": budget_minutes, "hypothesis": hypothesis,
        "state": "open", "attempts": 0, "session": None, "created": utc_now(), "updated": utc_now(), "notes": [],
    }
    ledger["tasks"].append(task)
    save(root, ledger)
    return task


def update(root: Path, task_id: str, *, state: str | None = None, session: str | None = None,
           note: str | None = None, handoff: str | None = None) -> dict:
    ledger = load(root)
    task = find(ledger, task_id)
    if not task:
        raise HarnessError(f"unknown task {task_id}")
    if state:
        if state not in TASK_STATES:
            raise HarnessError(f"state must be one of {sorted(TASK_STATES)}")
        if state == "in_progress":
            blocked = [d for d in task["depends_on"] if (find(ledger, d) or {}).get("state") != "done"]
            if blocked:
                raise HarnessError(f"dependencies not done: {blocked}")
            task["attempts"] += 1
            if task.get("hypothesis") and task["attempts"] > MAX_ATTEMPTS_PER_HYPOTHESIS:
                raise HarnessError(f"{task_id}: hypothesis attempted {MAX_ATTEMPTS_PER_HYPOTHESIS} times; "
                                   "record a blocker or a new hypothesis instead of retrying")
        if state == "done" and not (handoff or task.get("handoff")):
            raise HarnessError("done requires --handoff path to the handoff file")
        task["state"] = state
    if session:
        task["session"] = session
    if handoff:
        if not (root / handoff).is_file():
            raise HarnessError(f"handoff file not found: {handoff}")
        task["handoff"] = handoff
    if note:
        task["notes"].append({"at": utc_now(), "text": note[:2000]})
    task["updated"] = utc_now()
    save(root, ledger)
    return task


def gate_status(ledger: dict, gate: str) -> str | None:
    ts = [t for t in ledger["tasks"] if t.get("gate") == gate and t.get("state") != "cancelled"]
    if not ts:
        return None
    states = {t["state"] for t in ts}
    for s in ("blocked", "in_progress", "failed", "partial", "done", "open"):
        if s in states:
            return GATE_STATUS_FROM_TASK[s]
    return None


# ------------------------------------------------------------ experiments memory
def config_hash(config: Any) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]


def add_experiment(root: Path, *, gate: str, hypothesis: str, config: Any, outcome: str, evidence: str, lesson: str) -> dict:
    if outcome not in {"supported", "refuted", "inconclusive", "aborted"}:
        raise HarnessError("outcome must be supported|refuted|inconclusive|aborted")
    rec = {"at": utc_now(), "gate": gate, "hypothesis": hypothesis, "config_hash": config_hash(config),
           "config": config, "outcome": outcome, "evidence": evidence, "lesson": lesson}
    path = root / EXPERIMENTS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def prior_experiments(root: Path, config: Any = None, hypothesis: str | None = None) -> list[dict]:
    path = root / EXPERIMENTS_FILE
    if not path.exists():
        return []
    want = config_hash(config) if config is not None else None
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if want and rec.get("config_hash") == want:
            out.append(rec)
        elif hypothesis and hypothesis.lower() in rec.get("hypothesis", "").lower():
            out.append(rec)
    return out
