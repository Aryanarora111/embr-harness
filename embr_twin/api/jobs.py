"""Background jobs: campaigns, recorded episodes and exact-replay checks.

Each job runs in its own low-priority process (`python -m embr_twin.api.jobs <dir>`), one at a time, so a
live session keeps its real-time rate. A job is a folder under runs/: job.json in, status.json and
results out. Cancelling writes a `cancel` file and, if the job does not stop soon, ends that process.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from embr_twin.api.envelope import env
from embr_twin.api.scenarios import ScenarioStore, World, runs_dir, write_json

ROOT = Path(__file__).resolve().parents[2]
FINAL = ("done", "cancelled", "failed", "interrupted")
TIMEOUT_S = 6 * 3600.0


def read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return default


class JobManager:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or runs_dir()) / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock, self.queue, self.running = threading.Lock(), [], {}
        self._stop = threading.Event()
        for d in self.root.iterdir():  # a job of a server that is gone
            st = read_json(d / "status.json", {})
            if st.get("state") not in FINAL and not _alive(st.get("pid")):
                write_json(d / "status.json", {**st, "state": "interrupted", "message": "the server stopped before the job finished"})
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def submit(self, kind: str, spec: dict) -> str:
        jid = f"{kind[0]}{secrets.token_hex(5)}"
        d = self.root / jid
        write_json(d / "job.json", {"id": jid, "kind": kind, "created_utc": _now(), **spec})
        write_json(d / "status.json", {"state": "queued", "message": None})
        with self.lock:
            self.queue.append(jid)
        return jid

    def dir(self, jid: str) -> Path:
        d = self.root / jid
        if not jid.isalnum() or not (d / "job.json").exists():
            raise KeyError(f"no job {jid!r}")
        return d

    def cancel(self, jid: str) -> dict:
        d = self.dir(jid)
        with self.lock:
            if jid in self.queue:
                self.queue.remove(jid)
                write_json(d / "status.json", {"state": "cancelled", "message": "cancelled before it started"})
            elif jid in self.running:
                (d / "cancel").touch()
                self.running[jid]["cancel_at"] = time.monotonic()
        return self.status(jid)

    def status(self, jid: str) -> dict:
        d = self.dir(jid)
        return {**read_json(d / "job.json", {}), **read_json(d / "status.json", {})}

    def list(self, kind: str) -> list[dict]:
        out = [self.status(d.name) for d in self.root.iterdir() if (d / "job.json").exists()]
        return sorted((j for j in out if j.get("kind") == kind), key=lambda j: j["created_utc"], reverse=True)

    def _loop(self) -> None:
        while not self._stop.wait(0.2):
            with self.lock:
                for jid, r in list(self.running.items()):
                    code, d = r["proc"].poll(), self.root / jid
                    if code is None:
                        late = r.get("cancel_at") and time.monotonic() - r["cancel_at"] > 5.0
                        if late or time.monotonic() - r["t0"] > TIMEOUT_S:
                            r["proc"].terminate()
                            r["killed"] = "cancelled" if late else "failed"
                        continue
                    st = read_json(d / "status.json", {})
                    if st.get("state") not in FINAL:
                        state = r.get("killed") or "failed"
                        write_json(d / "status.json", {**st, "state": state, "message": "stopped on request" if state == "cancelled"
                                                       else f"worker ended with code {code}; see worker.log"})
                    del self.running[jid]
                if self.queue and not self.running:
                    jid = self.queue.pop(0)
                    d = self.root / jid
                    environ = {**os.environ, "OMP_NUM_THREADS": "1", "EMBR_RUNS_DIR": str(self.root.parent),
                               "PYTHONPATH": os.pathsep.join([str(ROOT), *filter(None, [os.environ.get("PYTHONPATH")])])}
                    with open(d / "worker.log", "w") as log:
                        p = subprocess.Popen([sys.executable, "-m", "embr_twin.api.jobs", str(d)], cwd=ROOT, env=environ, stdout=log,
                                             stderr=subprocess.STDOUT)
                    self.running[jid] = {"proc": p, "t0": time.monotonic()}

    def close(self) -> None:
        self._stop.set()
        self.thread.join(timeout=2)
        for jid, r in self.running.items():
            r["proc"].terminate()
            try:
                r["proc"].wait(timeout=5)
            except subprocess.TimeoutExpired:
                r["proc"].kill()
            st = read_json(self.root / jid / "status.json", {})
            if st.get("state") not in FINAL:
                write_json(self.root / jid / "status.json", {**st, "state": "interrupted", "message": "the server stopped"})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (TypeError, ValueError, OSError):
        return False


# ---- campaign results ----------------------------------------------------------------------------
EVENT_LABELS = {"collision": "Touched an obstacle", "stuck": "Stuck at some point", "unsafe_tilt": "Unsafe tilt", "tipped": "Tipped over",
                "timeout": "Ran out of time"}


def campaign_view(job: dict, d: Path) -> dict:
    """k/N with intervals per controller, plus the paired comparison when both controllers ran the same worlds."""
    from embr_harness.reference.stats import clopper_pearson, wilson
    from embr_twin.montecarlo import compare, summarise

    s, src = job["scenario_record"], f"run:{job['id']}"
    prob = lambda k, n: {"count": env(k, "count", "COMPUTED", src), "rate": env(k / n, "1", "COMPUTED", src),  # noqa: E731
                         "ci95": env(list(wilson(k, n)), "1", "COMPUTED", f"{src} Wilson 95% interval")}
    out = []
    for c in job["controllers"]:
        rows = _rows(d / c)
        n = len(rows)
        item = {"controller": c, "requested": env(job["n"], "count", "SOURCE", "campaign request"), "finished": env(n, "count", "COMPUTED", src),
                "success": None, "outcomes": [], "events": [], "conditioning": None, "travel_time_p50": None, "seeds": []}
        if n:
            sm = summarise(rows)
            k = sm["success"]
            item["success"] = prob(k, n)
            if min(k, n - k) <= 5:
                item["success"]["ci95_exact"] = env(list(clopper_pearson(k, n)), "1", "COMPUTED", f"{src} Clopper-Pearson 95% interval")
            item["outcomes"] = [{"name": o, **prob(v, n)} for o, v in sorted(sm["outcomes"].items(), key=lambda q: -q[1])]
            item["events"] = [{"name": e, "label": EVENT_LABELS[e], **prob(v["count"], n)} for e, v in sm["event_probability"].items()]
            tt = sm.get("travel_time_s_success")
            item["travel_time_p50"] = env(tt["p10_p50_p90"][1] if tt else None, "s", "COMPUTED", f"{src} median of successful episodes")
            lo, hi = wilson(k, n)
            item["conditioning"] = (
                f"In simulation (terrain {s['terrain_id']}, parameters {job['prior']}, rover {s['rover']}, controller {c} at commit "
                f"{(job.get('commit') or 'unknown')[:8]}), {k} of {n} episodes succeeded (95% CI {100 * lo:.0f}–{100 * hi:.0f}%). "
                "This is conditional on the uncalibrated model, its assumed parameter distributions and this controller version. "
                "It is not the chance that the real rover succeeds.")
            item["seeds"] = [{"seed": r["seed"], "outcome": r["outcome"]} for r in rows]
        out.append(item)
    names = [o["name"] for i in out for o in i["outcomes"]]
    for i in out:  # an ending only the other controller had is a counted zero here, not a missing value
        n, have = len(i["seeds"]), {o["name"] for o in i["outcomes"]}
        if n:
            i["outcomes"] += [{"name": o, **prob(0, n)} for o in dict.fromkeys(names) if o not in have]
    paired = None
    if len(job["controllers"]) == 2 and all(i["seeds"] for i in out):
        a, b = job["controllers"]
        try:
            p = compare(d / a, d / b)
            C = lambda v, u, w="": env(v, u, "COMPUTED", src + w)  # noqa: E731
            paired = {"a": a, "b": b, "pairs": C(p["paired_episodes"], "count"), "success_a": C(p["success_a"], "count"),
                      "success_b": C(p["success_b"], "count"), "only_a": C(p["only_a_succeeded"], "count"),
                      "only_b": C(p["only_b_succeeded"], "count"), "p_value": C(p["mcnemar_exact_p"], "1", " exact McNemar test"),
                      "difference": C(p["rate_diff_a_minus_b"], "1"),
                      "difference_ci95": C(p["rate_diff_ci95_newcombe_independent"], "1", " Newcombe 95% interval, runs treated as independent"),
                      "note": "Both controllers drove the same sampled worlds. The p-value uses only the worlds where one succeeded and the other did not."}
        except ValueError:
            pass
    keep = ("id", "state", "message", "created_utc", "seed_base", "controllers", "scenario", "scenario_version", "prior")
    return {**{k: job.get(k) for k in keep}, "title": s["title"], "current": job.get("current"), "results": out, "paired": paired}


def _rows(d: Path) -> list[dict]:
    try:
        return [json.loads(line) for line in (d / "episodes.jsonl").read_text().splitlines() if line.endswith("}")]
    except OSError:
        return []


# ---- worker process --------------------------------------------------------------------------------
def _campaign(job: dict, d: Path, status, stop) -> None:
    from embr_twin import montecarlo
    from embr_twin.api.models import Scenario
    from embr_twin.api.session import run_headless

    s = Scenario(**job["scenario_record"])
    w = World.of(s)
    for c in job["controllers"]:
        (d / c).mkdir(exist_ok=True)
        with open(d / c / "episodes.jsonl", "w") as f:
            def on_row(row: dict) -> None:
                f.write(json.dumps(row, default=float) + "\n")
                f.flush()

            status(current=c)
            if w.sampled_only and c in ("classical", "baseline"):
                montecarlo.run({"classical": "planner"}.get(c, c), job["n"], w.prior, s.rover, 1, job["seed_base"], on_row=on_row, should_stop=stop)
            else:
                for seed in range(job["seed_base"], job["seed_base"] + job["n"]):
                    r = run_headless(s, seed, c, stop) if not stop() else None
                    if r is None:
                        break
                    on_row(_row(r))
                    r.env.close()


def _row(r) -> dict:
    """A headless episode in the row format `montecarlo.summarise` reads."""
    e, m = r.env, r.judged["metrics"]
    return {"seed": r.seed, "outcome": "success" if r.judged["success"] else str(r.judged["outcome"]).lower(), "sim_time_s": e.t,
            "contact_steps": e._contact_steps, "max_tilt_rad": e._max_tilt, "path_length_m": e._path_len, "stuck": e._stuck,
            "max_patch_slope_deg": r.reset_info["max_patch_slope_deg"], **{f"judge_{k}": v["value"] for k, v in m.items()},
            **(r.reset_info["scene"] or {})}


def _episode(job: dict, d: Path, status, stop) -> None:
    from embr_twin.api.models import Scenario
    from embr_twin.api.session import run_headless

    r = run_headless(Scenario(**job["scenario_record"]), job["seed"], job["controller"], stop,
                     lambda t, lim: status(progress_s=env(t, "s", "SIM_STATE", "simulation clock")), commit=job.get("commit"))
    if r is not None:
        status(replay_id=r.save_replay())


def _verify(job: dict, d: Path, status, stop) -> None:
    from embr_twin.api.recording import verify

    res = verify(job["replay_id"], stop)
    src = f"re-execution of {job['replay_id']}"
    status(result={"exact": res["exact"], "world_matches": res["world_matches"],
                   "ticks_compared": env(res["ticks_compared"], "count", "COMPUTED", src),
                   "ticks_recorded": env(res["ticks_recorded"], "count", "COMPUTED", src),
                   "max_position_error": env(res["max_position_error_m"], "m", "COMPUTED", src)})


def main(argv: list[str]) -> int:
    d = Path(argv[0])
    job, st = read_json(d / "job.json"), {"state": "running", "message": None, "pid": os.getpid()}
    lock = threading.Lock()

    def status(**kw) -> None:
        with lock:
            st.update(kw)
            write_json(d / "status.json", st)

    status()
    try:
        os.nice(10)
    except OSError:
        pass
    stop = (d / "cancel").exists
    try:
        {"campaign": _campaign, "episode": _episode, "verify": _verify}[job["kind"]](job, d, status, stop)
    except Exception as e:  # noqa: BLE001 - the reason belongs in the job record
        traceback.print_exc()
        status(state="failed", message=f"{type(e).__name__}: {e}")
        return 1
    status(state="cancelled" if stop() else "done", current=None)
    return 0


__all__ = ["JobManager", "ScenarioStore", "campaign_view"]

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
