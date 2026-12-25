#!/usr/bin/env bash
# EMBR mission control: one command, one process. Simulation only; nothing here talks to a real rover.
#
#   ./run_demo.sh                 start it and print the address (Ctrl-C stops it)
#   ./run_demo.sh --port 9000     use another port (default 8770)
#   ./run_demo.sh --smoke         start on a free port, check it end to end, stop; non-zero exit on failure
#
# Python: $EMBR_PYTHON, else the active virtual environment, else .venv next to this file (created if missing).
# Rover simulator: $EMBR_SIM_DIR, else embr_autonomy/simulation/mujoco in this repository, if not installed yet.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

SMOKE=0
PORT=8770
while [ $# -gt 0 ]; do
  case "$1" in
    --smoke) SMOKE=1 ;;
    --port) [ $# -ge 2 ] || { echo "--port needs a number" >&2; exit 2; }; PORT="$2"; shift ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done
say() { printf '[embr] %s\n' "$*"; }
die() { printf '[embr] %s\n' "$*" >&2; exit 1; }

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
if [ -n "${EMBR_PYTHON:-}" ]; then PY="$EMBR_PYTHON"
elif [ -n "${VIRTUAL_ENV:-}" ]; then PY="$VIRTUAL_ENV/bin/python"
else
  if [ ! -x .venv/bin/python ]; then
    say "creating .venv"
    python3 -m venv .venv || die "could not create a virtual environment"
  fi
  PY="$PWD/.venv/bin/python"
fi
command -v "$PY" >/dev/null || die "no Python at $PY"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Python 3.11 or newer is needed"

if ! "$PY" -c 'import fastapi, uvicorn, websockets, httpx, mujoco, numpy, gymnasium, stable_baselines3, trimesh' 2>/dev/null; then
  say "installing the Python packages (the first time takes a few minutes)"
  "$PY" -m pip install -q -r embr_twin/requirements.txt || die "installing the Python packages failed"
fi
if ! "$PY" -c 'import embr_local_sim' 2>/dev/null; then
  SIM="${EMBR_SIM_DIR:-embr_autonomy/simulation/mujoco}"
  [ -f "$SIM/pyproject.toml" ] || die "the rover simulator embr_local_sim is not installed and not in $SIM; set EMBR_SIM_DIR to embr_autonomy/simulation/mujoco of an EMBR-AutoBot checkout"
  say "installing the rover simulator from $SIM"
  "$PY" -m pip install -q -e "$SIM" || die "installing embr_local_sim failed"
fi

"$PY" - <<'PYEOF' || die "the web app could not be built"
from embr_twin.checks.app_server import ensure_web
print("[embr] web app ready:", ensure_web(), flush=True)
PYEOF

if [ "$SMOKE" = 1 ]; then exec "$PY" -m embr_twin.checks.smoke; fi
exec "$PY" -m embr_twin.api.app --port "$PORT"
