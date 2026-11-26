#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${JARVIS_VENV:-$ROOT/.venv-lite}"
PYTHON="${PYTHON:-python3}"

"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10) or sys.version_info >= (3, 14))' \
  || { echo "Python 3.10 a 3.13 é necessário." >&2; exit 1; }

"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r "$ROOT/requirements-lite.txt"
"$VENV/bin/python" -m pip install --quiet --no-deps -e "$ROOT"

"$VENV/bin/python" - <<'PY'
import sys
from openjarvis.jarvis_core import load_settings, open_runtime

runtime = open_runtime(load_settings())
runtime.close()
print(f"ok: núcleo carregado ({sys.version.split()[0]})")
PY

echo "Ative com: source $VENV/bin/activate"
echo "Perfil leve: export OPENJARVIS_CONFIG=$ROOT/configs/openjarvis/jarvis-lite.toml"
