"""Bounded long-running jobs (training, Monte Carlo batches).

Agents start long work through `harness job run --timeout ... -- CMD` instead of
detaching processes. Each job gets its own process group, a deadline, a pid file
and a log, so the loop can stop overdue or orphaned jobs. One heavy job at a time
by default (M2 has 8 CPU cores and unified memory shared with the UI).
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from .common import RUNS_DIR, HarnessError, check_id, utc_now, write_json_atomic

JOBS_DIR = RUNS_DIR / "jobs"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def list_jobs(root: Path) -> list[dict]:
    out = []
    for meta in sorted((root / JOBS_DIR).glob("*/job.json")):
        info = json.loads(meta.read_text())
        info["alive"] = bool(info.get("pid")) and info.get("exit") is None and _alive(int(info["pid"]))
        out.append(info)
    return out


def run_job(root: Path, name: str, timeout_s: int, cmd: list[str], heavy: bool = True, detach: bool = True) -> dict:
    check_id(name, "job name")
    if not cmd:
        raise HarnessError("command required after --")
    if timeout_s <= 0 or timeout_s > 12 * 3600:
        raise HarnessError("timeout must be in (0, 12h]")
    if heavy and any(j["alive"] and j.get("heavy") for j in list_jobs(root)):
        raise HarnessError("another heavy job is running; wait or stop it (harness job list)")
    job_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    d = root / JOBS_DIR / job_id
    d.mkdir(parents=True)
    meta = {"id": job_id, "name": name, "cmd": cmd, "heavy": heavy, "started": utc_now(),
            "deadline_epoch": time.time() + timeout_s, "timeout_s": timeout_s, "exit": None, "pid": None}
    # a small supervisor process enforces the deadline even if the agent session ends
    sup = [sys.executable, "-c", _SUPERVISOR, str(d), str(timeout_s), json.dumps(cmd), str(root)]
    proc = subprocess.Popen(sup, cwd=root, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    meta["pid"] = proc.pid
    write_json_atomic(d / "job.json", meta)
    if not detach:
        proc.wait()
        meta = json.loads((d / "job.json").read_text())
    return meta


def stop_job(root: Path, job_id: str) -> bool:
    meta_path = root / JOBS_DIR / job_id / "job.json"
    if not meta_path.exists():
        raise HarnessError(f"unknown job {job_id}")
    meta = json.loads(meta_path.read_text())
    pid = int(meta.get("pid") or 0)
    if pid and _alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        return True
    return False


def reap_overdue(root: Path, all_jobs: bool = False) -> list[str]:
    stopped = []
    for j in list_jobs(root):
        if j["alive"] and (all_jobs or time.time() > j["deadline_epoch"] + 30):
            if stop_job(root, j["id"]):
                stopped.append(j["id"])
    return stopped


_SUPERVISOR = r'''
import json, os, signal, subprocess, sys, time
d, timeout, cmd, root = sys.argv[1], float(sys.argv[2]), json.loads(sys.argv[3]), sys.argv[4]
meta_path = os.path.join(d, "job.json")
with open(os.path.join(d, "output.log"), "w") as log:
    child = subprocess.Popen(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    def stop(*_):
        child.terminate()
        try: child.wait(10)
        except subprocess.TimeoutExpired: child.kill()
    signal.signal(signal.SIGTERM, lambda *a: (stop(), None))
    try:
        code = child.wait(timeout=timeout); reason = "exited"
    except subprocess.TimeoutExpired:
        stop(); code = -9; reason = "timeout"
for _ in range(50):
    try:
        meta = json.load(open(meta_path)); break
    except Exception:
        time.sleep(0.1)
else:
    meta = {}
meta.update({"exit": code, "end_reason": reason, "ended": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
tmp = meta_path + ".tmp"
json.dump(meta, open(tmp, "w"), indent=2); os.replace(tmp, meta_path)
'''
