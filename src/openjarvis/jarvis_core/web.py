"""Web interface for the authorial Jarvis Core.

Local mode binds to loopback. Online mode requires HTTP Basic authentication
and should only be deployed behind the platform's HTTPS termination.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import platform
import re
import secrets
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from openjarvis.jarvis_core.assemble import build_jarvis
from openjarvis.jarvis_core.runtime import open_runtime

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = PROJECT_ROOT / "web"
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_started_at = time.time()
DEPLOYMENT_MODE = os.getenv("JARVIS_DEPLOYMENT", "local").strip().lower()
WEB_USERNAME = os.getenv("JARVIS_WEB_USERNAME", "jarvis")
WEB_PASSWORD = os.getenv("JARVIS_WEB_PASSWORD", "")
if DEPLOYMENT_MODE not in {"local", "online"}:
    raise RuntimeError("JARVIS_DEPLOYMENT deve ser 'local' ou 'online'.")
if DEPLOYMENT_MODE == "online" and not WEB_PASSWORD:
    raise RuntimeError("Defina JARVIS_WEB_PASSWORD antes de expor o JARVIS na Internet.")


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=512)
    remember: bool = False


def _session_signature(expires_at: int) -> str:
    key = hashlib.sha256((WEB_PASSWORD + ':jarvis-session-v1').encode()).digest()
    message = f'{WEB_USERNAME}:{expires_at}'.encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _valid_session(request) -> bool:
    value = request.cookies.get('jarvis_session', '')
    try:
        expires_raw, signature = value.split('.', 1)
        expires_at = int(expires_raw)
    except (ValueError, TypeError):
        return False
    if expires_at < int(time.time()):
        return False
    return secrets.compare_digest(signature, _session_signature(expires_at))


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session: str = Field(default="main", min_length=1, max_length=40)


class SessionInput(BaseModel):
    session: str = Field(default="main", min_length=1, max_length=40)


def _session(value: str) -> str:
    if not SESSION_RE.fullmatch(value):
        raise HTTPException(400, "Identificador de sessão inválido.")
    return value


def _task_json(task: Any) -> dict[str, Any]:
    return {
        "id": task.id,
        "goal": task.goal,
        "status": task.status,
        "error": task.error,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "steps": [
            {
                "description": step.description,
                "tool": step.tool,
                "status": step.status,
                "result": step.result,
            }
            for step in task.steps
        ],
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime = open_runtime()
    app.state.runtime = runtime
    app.state.jarvis = build_jarvis(runtime)
    app.state.lock = threading.RLock()
    try:
        yield
    finally:
        runtime.close()


app = FastAPI(
    title="JARVIS Command Center",
    version="1.0.0",
    description="Web interface for the shared Jarvis Core runtime.",
    lifespan=lifespan,
)


@app.middleware("http")
async def protect_remote_access(request, call_next):
    """Protect the app with a signed, HttpOnly browser session."""
    path = request.url.path
    if path == "/health" or path == "/login" or path == "/auth/login" or path == "/auth/logout" or path.startswith("/assets/") or not WEB_PASSWORD:
        return await call_next(request)

    authenticated = _valid_session(request)
    if not authenticated:
        if path == "/" or path.endswith(".html"):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"detail": "Autenticação necessária."}, status_code=401)
    return await call_next(request)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/core/status")
def status() -> dict[str, Any]:
    runtime = app.state.runtime
    return {
        "ok": True,
        "name": "JARVIS",
        "mode": DEPLOYMENT_MODE,
        "autonomy": runtime.settings.autonomy,
        "consultants_enabled": runtime.settings.consult_enabled,
        "uptime_seconds": int(time.time() - _started_at),
        "tasks_total": len(runtime.tasks.list()),
    }


@app.get("/api/core/system")
def system_info() -> dict[str, Any]:
    """Read-only, best-effort host diagnostics; no process control is exposed."""
    memory: dict[str, float | None] = {"ram_total_mb": None, "ram_used_mb": None, "ram_percent": None}
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        values: dict[str, int] = {}
        for line in meminfo.read_text().splitlines():
            key, _, rest = line.partition(":")
            parts = rest.split()
            if parts and parts[0].isdigit():
                values[key] = int(parts[0])
        total = values.get("MemTotal")
        available = values.get("MemAvailable")
        if total and available is not None:
            used = total - available
            memory = {
                "ram_total_mb": round(total / 1024),
                "ram_used_mb": round(used / 1024),
                "ram_percent": round(used / total * 100, 1),
            }
    disk = shutil.disk_usage(Path.home())
    try:
        load_1m = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        load_1m = None
    return {
        "platform": platform.system(),
        "cpu_load_1m": load_1m,
        **memory,
        "disk_total_gb": round(disk.total / (1024 ** 3), 1),
        "disk_used_gb": round(disk.used / (1024 ** 3), 1),
        "disk_percent": round(disk.used / disk.total * 100, 1) if disk.total else None,
    }


@app.get("/api/core/modules")
def modules() -> dict[str, Any]:
    """Report module availability without pretending external services are connected."""
    return {
        "items": [
            {"id": "core", "name": "Núcleo JARVIS", "group": "Sistema", "status": "online",
             "description": "Interpretação, planejamento, tarefas, permissões e memória persistente no host.",
             "detail": "Operacional no servidor que hospeda o núcleo." if DEPLOYMENT_MODE == "online" else "Operacional neste dispositivo."},
            {"id": "computer", "name": "Computador", "group": "Sistema",
             "status": "local" if DEPLOYMENT_MODE == "local" else "unavailable",
             "description": "Ferramentas locais limitadas pelas pastas permitidas e pelo portão de permissões.",
             "detail": "Acesso controlado; ações sensíveis exigem autorização." if DEPLOYMENT_MODE == "local" else "O servidor online não tem acesso ao computador físico do usuário."},
            {"id": "voice", "name": "Voz", "group": "Interface", "status": "available",
             "description": "Reconhecimento de fala e resposta por voz no navegador.",
             "detail": "Disponível na interface; depende das permissões do navegador."},
            {"id": "self_code", "name": "Autoinspeção de código", "group": "Desenvolvimento", "status": "available",
             "description": "Pesquisa e leitura controlada dos arquivos do próprio projeto JARVIS.",
             "detail": "Somente leitura; limitado ao checkout do projeto. Não altera arquivos nem acessa segredos."},
            {"id": "github", "name": "GitHub", "group": "Desenvolvimento", "status": "planned",
             "description": "Consultar repositórios, issues, commits e preparar alterações.",
             "detail": "Integração ainda não conectada ao runtime local."},
            {"id": "vscode", "name": "VS Code", "group": "Desenvolvimento", "status": "planned",
             "description": "Analisar projetos, localizar erros e auxiliar no desenvolvimento.",
             "detail": "Integração ainda não conectada ao runtime local."},
            {"id": "gmail", "name": "Gmail", "group": "Comunicação", "status": "planned",
             "description": "Organizar e resumir mensagens e preparar rascunhos.",
             "detail": "OAuth não configurado; nenhum e-mail é acessado ou enviado."},
            {"id": "whatsapp", "name": "WhatsApp", "group": "Comunicação", "status": "planned",
             "description": "Preparar respostas e trabalhar com canais oficialmente autorizados.",
             "detail": "Canal não conectado; nenhum envio é realizado."},
            {"id": "games", "name": "Jogos", "group": "Entretenimento", "status": "planned",
             "description": "Consultar informações e estatísticas por fontes compatíveis.",
             "detail": "Fontes externas ainda não configuradas."},
            {"id": "internet", "name": "Internet", "group": "Pesquisa", "status": "planned",
             "description": "Pesquisar, comparar fontes e apresentar referências.",
             "detail": "Pesquisa web ainda não integrada ao runtime autoral."},
        ]
    }


@app.get("/api/core/history")
def history(session: str = "main", limit: int = 80) -> dict[str, Any]:
    session = _session(session)
    limit = max(1, min(limit, 200))
    entries = app.state.runtime.history.recent(session, limit)
    return {
        "session": session,
        "items": [
            {"id": item.id, "time": item.ts, "role": item.role, "text": item.text}
            for item in entries
        ],
    }


@app.get("/api/core/tasks")
def tasks(limit: int = 30) -> dict[str, Any]:
    limit = max(1, min(limit, 100))
    items = app.state.runtime.tasks.list()
    items = sorted(items, key=lambda item: item.updated_at, reverse=True)[:limit]
    return {"items": [_task_json(item) for item in items]}


@app.post("/api/core/chat")
def chat(payload: ChatInput) -> dict[str, Any]:
    session = _session(payload.session)
    message = payload.message.strip()
    if not message:
        raise HTTPException(400, "A mensagem não pode estar vazia.")
    with app.state.lock:
        response = app.state.jarvis.handle(message, session=session)
    return {
        "kind": response.kind,
        "text": response.text,
        "task_id": response.task_id,
        "session": session,
    }


@app.post("/api/core/resume")
def resume(payload: SessionInput) -> dict[str, Any]:
    # The Core's permission gate remains authoritative for every resumed step.
    with app.state.lock:
        outcomes = app.state.jarvis.resume()
    return {
        "items": [
            {"task_id": item.task.id, "ok": item.ok, "message": item.message}
            for item in outcomes
        ]
    }


@app.get("/login")
def login_page(request: Request):
    if _valid_session(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(WEB_DIR / "login.html")


@app.post("/auth/login")
def create_login(payload: LoginInput):
    username_ok = secrets.compare_digest(payload.username, WEB_USERNAME)
    password_ok = secrets.compare_digest(payload.password, WEB_PASSWORD)
    if not (username_ok and password_ok):
        raise HTTPException(401, "Usuário ou senha incorretos.")
    lifetime = 60 * 60 * 24 * 30 if payload.remember else 60 * 60 * 12
    expires_at = int(time.time()) + lifetime
    response = JSONResponse({"ok": True})
    response.set_cookie(
        "jarvis_session",
        f"{expires_at}.{_session_signature(expires_at)}",
        max_age=lifetime if payload.remember else None,
        expires=expires_at if payload.remember else None,
        httponly=True,
        secure=DEPLOYMENT_MODE == "online",
        samesite="lax",
        path="/",
    )
    return response


@app.post("/auth/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("jarvis_session", path="/", secure=DEPLOYMENT_MODE == "online", httponly=True, samesite="lax")
    return response


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local JARVIS website.")
    default_host = "0.0.0.0" if DEPLOYMENT_MODE == "online" else "127.0.0.1"
    parser.add_argument("--host", default=os.getenv("HOST", default_host))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8765")))
    args = parser.parse_args()
    if DEPLOYMENT_MODE == "local" and args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("No modo local, o site só pode iniciar em loopback.")
    if DEPLOYMENT_MODE == "online" and not WEB_PASSWORD:
        parser.error("Defina JARVIS_WEB_PASSWORD para habilitar acesso online.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
