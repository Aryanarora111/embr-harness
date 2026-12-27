"""One door to everything that runs without a screen.

    python -m embr_twin check       every part of the chain once, about 3 minutes; report in runs/check/
    python -m embr_twin mission     blind hot-spot search missions
    python -m embr_twin drives      many sampled drives to a point
    python -m embr_twin forecast    odds of each scenario: run, report, compare
    python -m embr_twin train       teach, practise, examine, keep the better policy
    python -m embr_twin exam        score one policy on the readiness worlds
    python -m embr_twin rover       measured values of the physical rover: template, build
    python -m embr_twin field       the first days with the physical rover: sheets, logs, what is missing

Add --help after a command for its options. The dashboard is ./run_demo.sh.
"""
from __future__ import annotations

import importlib
import sys

COMMANDS = {"check": "embr_twin.checks.chain", "mission": "embr_twin.eval.mission", "drives": "embr_twin.montecarlo",
            "forecast": "embr_twin.forecast.__main__", "train": "embr_twin.rl.pipeline", "exam": "embr_twin.rl.exam",
            "rover": "embr_twin.rover.measure", "field": "embr_twin.rover.field"}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] not in COMMANDS:
        print(f"unknown command {argv[0]!r}; choose one of: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2
    return int(importlib.import_module(COMMANDS[argv[0]]).main(argv[1:]) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
