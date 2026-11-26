#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

UV="$(command -v uv || true)"
if [[ -z "$UV" && -x "$HOME/.local/bin/uv" ]]; then UV="$HOME/.local/bin/uv"; fi
[[ -x "$UV" ]] || { echo "uv não encontrado. Instale pelo site oficial: https://docs.astral.sh/uv/"; exit 1; }
command -v node >/dev/null || { echo "Node.js 22.22+ é necessário."; exit 1; }
command -v npm >/dev/null || { echo "npm 11.19+ é necessário."; exit 1; }

echo "[1/4] Criando ambiente Python..."
"$UV" venv .venv --clear --seed --python python3.12
echo "[2/4] Instalando perfil leve + servidor web..."
"$UV" pip install --python .venv/bin/python -r requirements-lite.txt
"$UV" pip install --python .venv/bin/python fastapi uvicorn 'pydantic>=2' python-multipart
"$UV" pip install --python .venv/bin/python --no-deps -e .
echo "[3/4] Instalando dependências JavaScript..."
(cd frontend && npm ci --no-audit --no-fund)
echo "[4/4] Compilando a interface React..."
(cd frontend && NODE_OPTIONS=--max-old-space-size=1024 npm run build)

echo
echo "Ambiente pronto. Inicie com: ./scripts/run-web.sh"
echo "Rust/Cargo: opcionais para a versão web; necessários apenas para compilar o app nativo Tauri."
