"""Starts the real mission-control server in its own process, for the checks and acceptance tests.

Nothing here is a stand-in: `AppServer` runs `python -m embr_twin.api.app` on a free port with its own
runs folder, and `ensure_web` builds the web app from the locked packages when the build is missing or old.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "embr_autonomy" / "twin" / "web"
CHROMIUM = ("/opt/pw-browsers/chromium",)


def strict_json(raw: str):
    """json.loads that refuses NaN and Infinity, which are not JSON."""
    def bad(token):
        raise ValueError(f"{token} is not JSON")
    return json.loads(raw, parse_constant=bad)


def ensure_web() -> Path:
    """The built web app. Runs `npm ci` and the build if needed; raises with the output if that fails."""
    index = WEB / "dist" / "index.html"
    sources = [*WEB.glob("src/**/*"), WEB / "index.html", WEB / "package-lock.json", WEB / "vite.config.ts"]
    if index.exists() and (WEB / "node_modules").exists() and index.stat().st_mtime >= max(p.stat().st_mtime for p in sources):
        return index.parent
    npm = shutil.which("npm")
    if npm is None:
        raise FileNotFoundError("npm is not installed; the web app needs Node 22.18 or newer")
    steps = [] if (WEB / "node_modules").exists() else [[npm, "ci", "--no-audit", "--no-fund"]]
    for cmd in [*steps, [npm, "run", "build"]]:
        r = subprocess.run(cmd, cwd=WEB, capture_output=True, text=True, timeout=900)
        if r.returncode:
            raise RuntimeError(f"{' '.join(cmd[1:])} failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    return index.parent


def node() -> str | None:
    """Node 22.18 or newer (it runs the TypeScript helpers directly), or None."""
    exe = shutil.which("node")
    if not exe:
        return None
    v = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    return exe if (int(v[0]), int(v[1])) >= (22, 18) else None


def chromium() -> str | None:
    """An installed Chromium: $EMBR_CHROMIUM, the usual places, or the one Playwright manages."""
    for p in (os.environ.get("EMBR_CHROMIUM"), *CHROMIUM, shutil.which("chromium"), shutil.which("google-chrome")):
        if p and Path(p).exists():
            return p
    for base in (Path.home() / "Library/Caches/ms-playwright", Path.home() / ".cache/ms-playwright"):
        for pat in ("chromium-*/chrome-linux*/chrome", "chromium-*/chrome-mac*/*.app/Contents/MacOS/*"):
            found = sorted(base.glob(pat))
            if found:
                return str(found[-1])
    return None


class AppServer(contextlib.AbstractContextManager):
    def __init__(self, runs: Path | None = None, port: int = 0) -> None:
        self._tmp = None if runs else tempfile.TemporaryDirectory(prefix="embr-runs-")
        self.runs, self._port = Path(runs or self._tmp.name), port

    def __enter__(self) -> "AppServer":
        import httpx

        envv = {**os.environ, "EMBR_RUNS_DIR": str(self.runs), "PYTHONUNBUFFERED": "1", "OMP_NUM_THREADS": "1",
                "PYTHONPATH": os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)}
        self.log: list[str] = []
        self.proc = subprocess.Popen([sys.executable, "-m", "embr_twin.api.app", "--port", str(self._port)], cwd=ROOT, env=envv, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        threading.Thread(target=lambda: self.log.extend(iter(self.proc.stdout.readline, "")), daemon=True).start()
        try:
            t0, self.url = time.monotonic(), None
            while True:
                m = re.search(r"http://127\.0\.0\.1:(\d+)", "".join(self.log))
                if m:
                    self.url, self.port = m.group(0), int(m.group(1))
                    with contextlib.suppress(httpx.TransportError):
                        if httpx.get(self.url + "/api/health", timeout=20).status_code == 200:
                            break
                if self.proc.poll() is not None or time.monotonic() - t0 > 60:
                    raise RuntimeError("the server did not start:\n" + "".join(self.log[-40:]))
                time.sleep(0.05)
        except BaseException:
            self.__exit__()
            raise
        self.http = httpx.Client(base_url=self.url, timeout=60)
        return self

    def __exit__(self, *_exc) -> None:
        if getattr(self, "http", None):
            self.http.close()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        if self._tmp:
            self._tmp.cleanup()

    # ---- small helpers -------------------------------------------------------------------------
    def get(self, path: str, status: int = 200):
        r = self.http.get(path)
        assert r.status_code == status, f"GET {path}: {r.status_code} {r.text[:300]}"
        return strict_json(r.text)

    def post(self, path: str, body=None, status: int | None = None):
        r = self.http.post(path, json=body)
        ok = r.status_code == status if status else r.status_code < 300
        assert ok, f"POST {path}: {r.status_code} {r.text[:300]}"
        return strict_json(r.text)

    @contextlib.contextmanager
    def session(self, scenario: str = "quail-drive", seed: int = 2_000_003, controller: str = "hold", speed: float = 1.0):
        s = self.post("/api/sessions", {"scenario": scenario, "seed": seed, "controller": controller, "speed": speed})
        try:
            yield s
        finally:
            self.http.delete(f"/api/sessions/{s['session_id']}")

    def stream(self, session: dict) -> "Stream":
        return Stream(self.url.replace("http", "ws") + session["ws"])

    def job(self, jid: str, timeout: float = 600.0) -> dict:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            j = self.get(f"/api/jobs/{jid}")
            if j["state"] not in ("queued", "running"):
                return j
            time.sleep(0.2)
        raise TimeoutError(f"job {jid} still {j['state']} after {timeout} s")


class Stream(contextlib.AbstractContextManager):
    """A WebSocket client that keeps every raw message with its arrival time."""

    def __init__(self, url: str, **kw) -> None:
        self.url, self.kw, self.raw, self._seq = url, kw, [], 0

    def __enter__(self) -> "Stream":
        from websockets.sync.client import connect

        self.ws = connect(self.url, open_timeout=20, **self.kw)
        return self

    def __exit__(self, *_exc) -> None:
        self.ws.close()

    def recv(self, timeout: float = 10.0) -> dict:
        text = self.ws.recv(timeout=timeout)
        self.raw.append((time.monotonic(), text))
        return strict_json(text)

    def until(self, test, timeout: float = 20.0) -> dict:
        """The first message that passes `test`."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            m = self.recv(timeout)
            if test(m):
                return m
        raise TimeoutError("no such message arrived")

    def state(self, test=lambda s: True, timeout: float = 20.0) -> dict:
        return self.until(lambda m: m["type"] == "state" and test(m), timeout)

    def send(self, **msg) -> None:
        self.ws.send(json.dumps(msg))

    def stick(self, left: float, right: float, **kw) -> int:
        self._seq += 1
        self.send(type="teleop", left=left, right=right, seq=self._seq, **kw)
        return self._seq

    def drive(self, left: float, right: float, seconds: float, each=None) -> dict:
        """Hold the sticks: resend at 12 Hz as a person's client would. Returns the last state."""
        t0, sent, last = time.monotonic(), 0.0, None
        while time.monotonic() - t0 < seconds:
            if time.monotonic() - sent > 0.08:
                sent = time.monotonic()
                self.stick(left, right)
            m = self.recv()
            if m["type"] == "state":
                last = m
                if each:
                    each(m)
        return last
