"""Web interface for the authorial Jarvis Core.

Local mode binds to loopback. Online mode uses individual accounts, opaque
HttpOnly sessions, and a separate SQLite core database for each user.
"""
from __future__ import annotations

import argparse
import sqlite3
import uuid
import hashlib
import os
import platform
import re
import secrets
import shutil
import threading
import time
import httpx
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response as RawResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from openjarvis.jarvis_core.assemble import build_jarvis
from openjarvis.jarvis_core.runtime import open_runtime
from openjarvis.jarvis_core.settings import load_settings
from openjarvis.jarvis_core.permissions.policy import Action, Risk
from openjarvis.jarvis_core.weather_api import WeatherAPIError, get_weather

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = PROJECT_ROOT / "web"
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_started_at = time.time()
DEPLOYMENT_MODE = os.getenv("JARVIS_DEPLOYMENT", "local").strip().lower()
if DEPLOYMENT_MODE not in {"local", "online"}:
    raise RuntimeError("JARVIS_DEPLOYMENT deve ser 'local' ou 'online'.")


class LoginInput(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    remember: bool = True


class RegisterInput(LoginInput):
    pass


def _auth_db_path() -> Path:
    return Path(os.getenv("JARVIS_HOME", "/tmp/jarvis")) / "accounts.sqlite3"


@contextmanager
def _auth_connection():
    path = _auth_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
      CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
        password_hash TEXT NOT NULL, created_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL, created_at INTEGER NOT NULL
      );
      CREATE INDEX IF NOT EXISTS sessions_user_id ON sessions(user_id);
    """)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return f"{salt.hex()}${digest.hex()}"


def _password_valid(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        candidate = _password_hash(password, bytes.fromhex(salt_hex)).split("$", 1)[1]
        return secrets.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def _issue_session(response: JSONResponse, user_id: str, remember: bool) -> None:
    token = secrets.token_urlsafe(48)
    lifetime = 60 * 60 * 24 * 30 if remember else 60 * 60 * 12
    now = int(time.time())
    with _auth_connection() as conn:
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, now + lifetime, now))
    response.set_cookie("jarvis_session", token, max_age=lifetime if remember else None,
        expires=now + lifetime if remember else None, httponly=True,
        secure=DEPLOYMENT_MODE == "online", samesite="lax", path="/")


def _authenticated_user(request: Request) -> str | None:
    token = request.cookies.get("jarvis_session", "")
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    with _auth_connection() as conn:
        row = conn.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>=?",
                           (token_hash, now)).fetchone()
        conn.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
    return str(row["user_id"]) if row else None


class _MobileExternalApprover:
    """The owner enabled external AI consultation for this assistant.

    Keep the approval narrowly scoped: other external/system actions still
    require an interactive approval flow and remain denied in the hosted app.
    """
    def approve(self, action: Action, reason: str) -> bool:
        return action.tool == "advisor" and action.risk is Risk.EXTERNAL


def _user_runtime(request: Request):
    user_id = request.state.user_id
    with app.state.runtime_lock:
        runtime = app.state.runtimes.get(user_id)
        if runtime is None:
            home = Path(os.getenv("JARVIS_HOME", "/tmp/jarvis")) / "accounts" / user_id
            settings = load_settings(home=home)
            runtime = open_runtime(settings, approver=_MobileExternalApprover())
            app.state.runtimes[user_id] = runtime
            app.state.jarvis_instances[user_id] = build_jarvis(runtime)
            app.state.locks[user_id] = threading.RLock()
        return runtime


class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session: str = Field(default="main", min_length=1, max_length=40)


class SpeechInput(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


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
    with _auth_connection():
        pass
    app.state.runtimes = {}
    app.state.runtime_lock = threading.RLock()
    app.state.jarvis_instances = {}
    app.state.locks = {}
    try:
        yield
    finally:
        for runtime in app.state.runtimes.values():
            runtime.close()


app = FastAPI(
    title="JARVIS Command Center",
    version="1.0.0",
    description="Web interface with isolated accounts and per-user Jarvis Core databases.",
    lifespan=lifespan,
)


@app.middleware("http")
async def protect_remote_access(request, call_next):
    path = request.url.path
    public = {"/health", "/login", "/auth/login", "/auth/register", "/auth/logout"}
    if path in public or path.startswith("/assets/"):
        return await call_next(request)
    user_id = _authenticated_user(request)
    if not user_id:
        if path == "/" or path.endswith(".html"):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"detail": "Autenticação necessária."}, status_code=401)
    request.state.user_id = user_id
    return await call_next(request)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/external/weather")
def external_weather(request: Request, city: str = "Campos do Jordão") -> dict[str, Any]:
    """Consulta o serviço externo pelo backend Python, usando requests."""
    try:
        return get_weather(city)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except WeatherAPIError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/core/status")
def status(request: Request) -> dict[str, Any]:
    runtime = _user_runtime(request)
    return {
        "ok": True,
        "name": "JARVIS",
        "mode": DEPLOYMENT_MODE,
        "autonomy": runtime.settings.autonomy,
        "consultants_enabled": runtime.settings.consult_enabled,
        "uptime_seconds": int(time.time() - _started_at),
        "tasks_total": len(runtime.tasks.list()),
    }


@app.get("/api/core/integrations")
def integrations(request: Request) -> dict[str, Any]:
    runtime = _user_runtime(request)
    providers = app.state.jarvis_instances[request.state.user_id]._advisor._router
    names = providers.names if providers else []
    return {
        "consult_enabled": runtime.settings.consult_enabled,
        "providers": names,
        "voice": {
            "provider": "elevenlabs",
            "available": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
            "voice": os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb"),
        },
    }


@app.post("/api/core/speech")
def speech(request: Request, payload: SpeechInput):
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "A voz ElevenLabs ainda não está configurada no servidor.")
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb").strip()
    model_id = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2").strip()
    try:
        with httpx.Client(timeout=90.0) as client:
            result = client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers={"xi-api-key": api_key, "Accept": "audio/mpeg", "Content-Type": "application/json"},
                json={"text": payload.text, "model_id": model_id,
                      "voice_settings": {"stability": 0.48, "similarity_boost": 0.82,
                                         "style": 0.28, "use_speaker_boost": True}},
            )
            if result.status_code in (401, 403):
                raise HTTPException(502, "A credencial da voz foi recusada pela ElevenLabs.")
            if result.status_code == 429:
                raise HTTPException(503, "A cota da voz ElevenLabs foi atingida.")
            result.raise_for_status()
            audio = result.content
    except HTTPException:
        raise
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "A geração de voz demorou demais.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Não foi possível gerar o áudio pela ElevenLabs.") from exc
    return RawResponse(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/core/system")
def system_info(request: Request) -> dict[str, Any]:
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
def modules(request: Request) -> dict[str, Any]:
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
def history(request: Request, session: str = "main", limit: int = 80) -> dict[str, Any]:
    session = _session(session)
    limit = max(1, min(limit, 200))
    entries = _user_runtime(request).history.recent(session, limit)
    return {
        "session": session,
        "items": [
            {"id": item.id, "time": item.ts, "role": item.role, "text": item.text}
            for item in entries
        ],
    }


@app.get("/api/core/tasks")
def tasks(request: Request, limit: int = 30) -> dict[str, Any]:
    limit = max(1, min(limit, 100))
    items = _user_runtime(request).tasks.list()
    items = sorted(items, key=lambda item: item.updated_at, reverse=True)[:limit]
    return {"items": [_task_json(item) for item in items]}


@app.post("/api/core/chat")
def chat(request: Request, payload: ChatInput) -> dict[str, Any]:
    session = _session(payload.session)
    message = payload.message.strip()
    if not message:
        raise HTTPException(400, "A mensagem não pode estar vazia.")
    runtime = _user_runtime(request)
    with app.state.locks[request.state.user_id]:
        response = app.state.jarvis_instances[request.state.user_id].handle(message, session=session)
    return {
        "kind": response.kind,
        "text": response.text,
        "task_id": response.task_id,
        "session": session,
    }


@app.post("/api/core/resume")
def resume(request: Request, payload: SessionInput) -> dict[str, Any]:
    # The Core's permission gate remains authoritative for every resumed step.
    _user_runtime(request)
    with app.state.locks[request.state.user_id]:
        outcomes = app.state.jarvis_instances[request.state.user_id].resume()
    return {
        "items": [
            {"task_id": item.task.id, "ok": item.ok, "message": item.message}
            for item in outcomes
        ]
    }


@app.get("/login")
def login_page(request: Request):
    if _authenticated_user(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(WEB_DIR / "login.html")


@app.post("/auth/register")
def register(payload: RegisterInput):
    username = payload.username.strip()
    user_id = uuid.uuid4().hex
    now = int(time.time())
    try:
        with _auth_connection() as conn:
            conn.execute("INSERT INTO users(id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                         (user_id, username, _password_hash(payload.password), now))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Esse nome de usuário já está em uso.")
    response = JSONResponse({"ok": True})
    _issue_session(response, user_id, payload.remember)
    return response


@app.post("/auth/login")
def create_login(payload: LoginInput):
    with _auth_connection() as conn:
        row = conn.execute("SELECT id, password_hash FROM users WHERE username=? COLLATE NOCASE",
                           (payload.username.strip(),)).fetchone()
    if not row or not _password_valid(payload.password, row["password_hash"]):
        raise HTTPException(401, "Usuário ou senha incorretos.")
    response = JSONResponse({"ok": True})
    _issue_session(response, str(row["id"]), payload.remember)
    return response


@app.post("/auth/logout")
def logout(request: Request):
    token = request.cookies.get("jarvis_session", "")
    if token:
        with _auth_connection() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?",
                         (hashlib.sha256(token.encode()).hexdigest(),))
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
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
