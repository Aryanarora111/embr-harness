"""`./run_demo.sh --smoke`: start the real server on a free port and use it once. Non-zero exit on any failure."""
from __future__ import annotations

import re
import time

from embr_twin.api.models import StateMessage
from embr_twin.checks.api_metrics import position
from embr_twin.checks.app_server import AppServer


def main() -> int:
    t0 = time.monotonic()

    def ok(text: str) -> None:
        print(f"[smoke] ok  {text}", flush=True)

    def need(cond, text: str) -> None:
        if not cond:
            raise AssertionError(text)

    try:
        with AppServer() as srv:
            h = srv.get("/api/health")
            need(h["ok"] and h["simulation_only"], f"health says {h}")
            ok(f"health at {srv.url}, MuJoCo {h['mujoco']}")
            page = srv.http.get("/")
            files = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text)
            need(page.status_code == 200 and 'id="root"' in page.text and files, f"page: {page.status_code} {page.text[:200]}")
            for f in files:
                need(srv.http.get(f).status_code == 200, f"{f} is missing")
            ok(f"page and {len(files)} files")
            with srv.session("quail-drive", 2_000_003, "manual") as s, srv.stream(s) as ws:
                a = ws.state()
                StateMessage.model_validate(a)
                t1, n = time.monotonic(), 0
                while time.monotonic() - t1 < 2:
                    n += ws.recv()["type"] == "state"
                need(n >= 20, f"only {n} states in 2 s; at least 20 are needed")
                ok(f"stream: {n} states in 2 s")
                b = ws.drive(1, 1, 3.0)
                moved = float(((position(b) - position(a))[:2] ** 2).sum() ** 0.5)
                need(moved > 0.2, f"the rover moved only {moved:.3f} m")
                ok(f"manual drive: {moved:.2f} m in 3 s")
                t2 = time.monotonic()
                srv.post(f"/api/sessions/{s['session_id']}/estop")
                m = ws.state(lambda q: q["supervisor"]["estop"])
                ms = 1e3 * (time.monotonic() - t2)
                t = m["t"]
                m = ws.state(lambda q: q["t"] > t + 1)
                need(abs(m["values"]["speed"]["value"]) < 0.05, f"still moving at {m['values']['speed']['value']} m/s after the e-stop")
                ok(f"e-stop: latched after {ms:.0f} ms, standing 1 s later")
    except Exception as e:  # noqa: BLE001 - this is the exit code of the whole launch
        print(f"[smoke] FAILED  {type(e).__name__}: {e}", flush=True)
        return 1
    print(f"[smoke] passed in {time.monotonic() - t0:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
