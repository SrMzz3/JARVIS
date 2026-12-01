#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="${JARVIS_ENV_FILE:-$HOME/.jarvis.env}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
export JARVIS_DEPLOYMENT=online
export OPENJARVIS_HOME="${OPENJARVIS_HOME:-$HOME/.openjarvis}"
export JARVIS_HOME="${JARVIS_HOME:-$OPENJARVIS_HOME/jarvis_core}"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
VENV_BIN="${JARVIS_VENV_BIN:-$HOME/.virtualenvs/jarvis/bin}"
exec "$VENV_BIN/uvicorn" --app-dir "$ROOT/src" --uds "${DOMAIN_SOCKET:?PythonAnywhere did not provide DOMAIN_SOCKET}" openjarvis.jarvis_core.web:app
