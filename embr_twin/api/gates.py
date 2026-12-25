"""Which controllers may drive, and why not. Learned policies need their gate VERIFIED."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from embr_twin.api.scenarios import runs_dir
from embr_twin.control.authority import CommandRefused

ROOT = Path(__file__).resolve().parents[2]
LEARNED = {"ppo": "G_ppo_flat", "sac": "G_sac", "hybrid": "G_hybrid"}
LABELS = {"hold": "Hold", "manual": "Manual", "classical": "Classical", "baseline": "Heading baseline", "ppo": "PPO",
          "sac": "SAC", "hybrid": "Hybrid"}
_cache: tuple[float, dict] | None = None
_lock = threading.Lock()


def gate_status(gate: str, ttl_s: float = 30.0) -> str:
    """Status from signed evidence only (the same computation as `harness status`)."""
    global _cache
    with _lock:
        if _cache is None or time.monotonic() - _cache[0] > ttl_s:
            try:
                import sys

                if str(ROOT / "embr_harness") not in sys.path:
                    sys.path.insert(0, str(ROOT / "embr_harness"))
                from harnesslib.checker import compute_status

                st = {k: v["status"] for k, v in compute_status(ROOT).items()}
            except Exception:  # noqa: BLE001 - no readable evidence means not verified
                st = {}
            _cache = (time.monotonic(), st)
        return _cache[1].get(gate, "UNKNOWN")


def model_path(name: str) -> Path:
    """The newest released policy of that algorithm (embr_twin/policies), else one trained on this machine."""
    from embr_twin.rl.learned import RELEASED

    algo, found = "ppo" if name == "hybrid" else name, []
    for c in RELEASED.glob("*/config.json"):
        if json.loads(c.read_text()).get("algo") == algo and (c.parent / "model.zip").exists():
            found.append((c.stat().st_mtime, c.parent / "model.zip"))
    if found:
        return max(found)[1]
    return runs_dir().parent / "policies" / ("ppo" if name == "hybrid" else name) / "model.zip"


def refusal(name: str, task: str = "drive") -> str | None:
    """Why this controller may not drive, or None."""
    if name in LEARNED:
        st = gate_status(LEARNED[name])
        if st != "VERIFIED":
            return f"gate {LEARNED[name]} is not verified (status {st}); a learned policy may not drive before that"
        if task == "search":
            return "no learned mission policy exists; the search runs on the classical mission executive"
        if not model_path(name).exists():
            return f"no trained model at {model_path(name)}"
    if name == "baseline" and task == "search":
        return "the heading baseline only drives to a point"
    return None


def controllers(task: str = "drive") -> list[dict]:
    out = []
    for name in LABELS:
        why = refusal(name, task)
        out.append({"name": name, "label": LABELS[name], "available": why is None, "reason": why,
                    "gate": LEARNED.get(name), "gate_status": gate_status(LEARNED[name]) if name in LEARNED else None})
    return out


def load(name: str, task: str, order=None):
    """The policy object behind a controller name. Refuses instead of falling back to another one."""
    why = refusal(name, task)
    if why:
        raise CommandRefused(why)
    if task == "search":
        from embr_twin.mission.executive import SearchMission

        return SearchMission(order)
    from embr_twin.rl.evaluate import load_policy

    spec = {"classical": "planner", "baseline": "baseline"}.get(name)
    return load_policy(spec or (f"hybrid:{model_path(name)}" if name == "hybrid" else str(model_path(name))))


def registry() -> dict:
    return json.loads((ROOT / "embr_harness" / "spec" / "parameter_registry.seed.json").read_text())
