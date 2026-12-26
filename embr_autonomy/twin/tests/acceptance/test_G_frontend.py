"""Gate G_frontend: the web app in a real browser against the real backend (Playwright, web/e2e)."""
import json
import re
import subprocess

import pytest

from embr_twin.checks import api_metrics
from embr_twin.checks.app_server import WEB, chromium, ensure_web, node

if node() is None:
    pytest.skip("Node 22.18 or newer is not installed", allow_module_level=True)
if chromium() is None:
    pytest.skip("no Chromium found; set EMBR_CHROMIUM or install one with Playwright", allow_module_level=True)

E2E = [
    "live view draws the rover where the simulation has it",
    "a displayed reading equals the backend",
    "every number on every tab says where it comes from",
    "without a backend the page never shows sample data",
    "keyboard takes over, drives, and stops on release @manual",
    "the space bar stops a moving rover and only a reset releases it @manual",
    "learned policies are off and say why",
    "ground truth is hidden until asked for, and labelled",
    "a scenario can be changed, saved and started",
    "a campaign shows counts, an interval and its conditions",
    "two recordings of one world play side by side and replay exactly",
    "Pine Trail is drawn where the physics has it, and on the small map",
    "the ground can be coloured by slope and by forecast risk, with a legend",
    "the robot camera is marked unavailable",
    "a finished run can be downloaded",
    "finished studies show where drives failed",
    "finished studies compare routes",
    "a drive along the whole trail plays back where it happened",
    "frame times of the live view while a mission runs",
]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    return api_metrics.e2e(tmp_path_factory.mktemp("e2e"))


@pytest.mark.parametrize("title", E2E)
def test_in_the_browser(run, title):
    assert title in run["tests"], (sorted(run["tests"]), run["errors"])
    assert run["tests"][title]["status"] == "passed", run["tests"][title]["error"]


def test_frame_rate_is_reported_with_its_renderer(run):
    f = run["measured"]["fps"]
    assert f["fps_p50"] > 0 and f["renderer"] and f["frames"] > 20  # the 30 fps limit itself is judged from metrics.json


def test_types_are_generated_from_the_committed_schema(tmp_path):
    ensure_web()
    out = tmp_path / "schema.d.ts"
    subprocess.run([node(), "node_modules/openapi-typescript/bin/cli.js", "src/api/schema.json", "-o", str(out)], cwd=WEB, check=True, capture_output=True, timeout=120)
    assert out.read_text() == (WEB / "src/api/schema.d.ts").read_text()


def test_packages_are_pinned_and_the_build_is_self_contained():
    pkg = json.loads((WEB / "package.json").read_text())
    for name, v in {**pkg["dependencies"], **pkg["devDependencies"]}.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", v), (name, v)
    assert (WEB / "package-lock.json").exists()
    dist = ensure_web()
    html = (dist / "index.html").read_text()
    css = "".join(p.read_text() for p in dist.glob("assets/*.css"))
    assert not re.search(r'(src|href)="https?:', html) and not re.search(r"url\([\"']?https?:", css)
