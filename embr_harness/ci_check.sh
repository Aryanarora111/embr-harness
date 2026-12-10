#!/usr/bin/env bash
# One command that a CI job (or you, locally) runs to check the harness itself.
# Usage: embr_harness/ci_check.sh            (from the kit or an installed repo root)
set -euo pipefail
PY="${EMBR_PYTHON:-python3}"
cd "$(dirname "$0")/.."
"$PY" embr_harness/harness.py validate
"$PY" -m pytest -q -p no:cacheprovider embr_harness/tests embr_harness/reference/tests
