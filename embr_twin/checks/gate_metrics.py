"""Produce the metrics file of one harness gate by measuring the code that is checked out.

    python -m embr_twin.checks.gate_metrics G_safety

The measurement lives in embr_twin/checks/metrics/<gate id in lower case>.py, as `measure() -> dict` holding the
values that the gate's thresholds name. A gate without that module has nothing measuring it, so this command
fails and the gate stays unverified. Never return constants or copy an earlier metrics.json there.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import platform
import re
import sys
from pathlib import Path

PACKAGE = "embr_twin.checks.metrics"
NO_GENERATOR = 3


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gate")
    ap.add_argument("--out", type=Path, help="default: embr_harness/evidence/<gate>/metrics.json")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\w+", a.gate):
        ap.error(f"invalid gate id {a.gate!r}")
    module = f"{PACKAGE}.{a.gate.lower()}"
    if importlib.util.find_spec(module) is None:
        print(f"{a.gate}: nothing measures this gate yet; write {module.replace('.', '/')}.py", file=sys.stderr)
        return NO_GENERATOR
    metrics = importlib.import_module(module).measure()
    text = json.dumps({**metrics, "generated_by": module, "measured_on": platform.platform()}, indent=2, allow_nan=False, default=lambda v: v.item())
    out = a.out or Path("embr_harness/evidence") / a.gate / "metrics.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
