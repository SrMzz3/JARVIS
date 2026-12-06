"""Web interface for the authorial Jarvis Core.

Local mode binds to loopback. Online mode uses individual accounts, opaque
HttpOnly sessions, and a separate SQLite core database for each user.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.responses import Response as RawResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from openjarvis.jarvis_core.assemble import build_jarvis
from openjarvis.jarvis_core.permissions.policy import Action, Risk
from openjarvis.jarvis_core.runtime import open_runtime
from openjarvis.jarvis_core.settings import load_settings
from openjarvis.jarvis_core.weather_api import WeatherAPIError, get_weather

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = PROJECT_ROOT / "web"
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_started_at = time.time()
DEPLOYMENT_MODE = os.getenv("JARVIS_DEPLOYMENT", "local").strip().lower()
if DEPLOYMENT_MODE not in {"local", "online"}:
    raise RuntimeError("JARVIS_DEPLOYMENT deve ser 'local' ou 'online'.")


def _fresh_integration_token(user_id: str, provider: str) -> dict[str, Any]:
    token_data = _load_integration_token(user_id, provider)
    if not token_data:
        raise HTTPException(409, f"Conecte {provider} primeiro.")
    expires_at = int(token_data.get("expires_at", 0) or 0)
    if (
        expires_at
        and expires_at < int(time.time()) + 90
        and token_data.get("refresh_token")
    ):
        if provider != "google":
            raise HTTPException(401, f"A sessão {provider} expirou; reconecte a conta.")
        cfg = _oauth_provider_config("google")
        try:
            with httpx.Client(timeout=25.0) as client:
                response = client.post(
                    cfg["token_url"],
                    data={
                        "client_id": cfg["client_id"],
                        "client_secret": cfg["client_secret"],
                        "refresh_token": token_data["refresh_token"],
                        "grant_type": "refresh_token",
                    },
                )
                response.raise_for_status()
            refreshed = response.json()
            token_data["access_token"] = refreshed["access_token"]
            token_data["expires_at"] = int(time.time()) + int(
                refreshed.get("expires_in", 3600)
            )
            _save_integration_token(user_id, provider, token_data)
        except Exception as exc:
            raise HTTPException(
                401, "A autorização Google expirou; reconecte sua conta."
            ) from exc
    return token_data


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
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url and DEPLOYMENT_MODE == "online":
        raise HTTPException(
            503, "Configure DATABASE_URL para ativar o banco persistente do JARVIS."
        )
    if database_url:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "DATABASE_URL está configurada, mas psycopg não está instalado."
            ) from exc
        conn = psycopg.connect(database_url, connect_timeout=10, row_factory=dict_row)
        try:
            statements = [
                "CREATE TABLE IF NOT EXISTS jarvis_users (id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at BIGINT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS jarvis_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES jarvis_users(id) ON DELETE CASCADE, expires_at BIGINT NOT NULL, created_at BIGINT NOT NULL)",
                "CREATE INDEX IF NOT EXISTS jarvis_sessions_user_id ON jarvis_sessions(user_id)",
                "CREATE TABLE IF NOT EXISTS jarvis_oauth_states (state TEXT PRIMARY KEY, user_id TEXT NOT NULL, provider TEXT NOT NULL, expires_at BIGINT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS jarvis_integrations (user_id TEXT NOT NULL, provider TEXT NOT NULL, token_ciphertext TEXT NOT NULL, connected_at BIGINT NOT NULL, PRIMARY KEY(user_id, provider))",
                "CREATE TABLE IF NOT EXISTS jarvis_user_preferences (user_id TEXT PRIMARY KEY REFERENCES jarvis_users(id) ON DELETE CASCADE, theme TEXT NOT NULL DEFAULT 'orbital', voice_engine TEXT NOT NULL DEFAULT 'browser', updated_at BIGINT NOT NULL)",
                "ALTER TABLE jarvis_user_preferences ADD COLUMN IF NOT EXISTS voice_engine TEXT NOT NULL DEFAULT 'browser'",
            ]
            for statement in statements:
                conn.execute(statement)
            conn.commit()

            class ConnectionAdapter:
                def __init__(self, raw):
                    self.raw = raw

                def execute(self, sql, params=()):
                    sql = (
                        sql.replace("users", "jarvis_users")
                        .replace("sessions", "jarvis_sessions")
                        .replace("oauth_states", "jarvis_oauth_states")
                        .replace("integrations", "jarvis_integrations")
                        .replace("user_preferences", "jarvis_user_preferences")
                    )
                    sql = sql.replace("?", "%s").replace("COLLATE NOCASE", "")
                    return self.raw.execute(sql, params)

                def commit(self):
                    self.raw.commit()

                def rollback(self):
                    self.raw.rollback()

            yield ConnectionAdapter(conn)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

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
      CREATE TABLE IF NOT EXISTS oauth_states (
        state TEXT PRIMARY KEY, user_id TEXT NOT NULL, provider TEXT NOT NULL,
        expires_at INTEGER NOT NULL
      );
      CREATE TABLE IF NOT EXISTS integrations (
        user_id TEXT NOT NULL, provider TEXT NOT NULL, token_ciphertext TEXT NOT NULL,
        connected_at INTEGER NOT NULL, PRIMARY KEY(user_id, provider)
      );
      CREATE TABLE IF NOT EXISTS user_preferences (
        user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        theme TEXT NOT NULL DEFAULT 'orbital',
        voice_engine TEXT NOT NULL DEFAULT 'browser', updated_at INTEGER NOT NULL
      );
    """)
    preference_columns = {row["name"] for row in conn.execute("PRAGMA table_info(user_preferences)")}
    if "voice_engine" not in preference_columns:
        conn.execute("ALTER TABLE user_preferences ADD COLUMN voice_engine TEXT NOT NULL DEFAULT 'browser'")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _oauth_cipher():
    key = os.getenv("JARVIS_OAUTH_ENCRYPTION_KEY", "").strip()
    if not key:
        raise HTTPException(
            503, "Falta configurar JARVIS_OAUTH_ENCRYPTION_KEY no servidor."
        )
    try:
        from cryptography.fernet import Fernet

        return Fernet(key.encode())
    except Exception as exc:
        raise HTTPException(
            503, "JARVIS_OAUTH_ENCRYPTION_KEY inválida; use uma chave Fernet."
        ) from exc


def _oauth_provider_config(provider: str) -> dict[str, str]:
    env = {
        "google": (
            "GOOGLE_OAUTH_CLIENT_ID",
            "GOOGLE_OAUTH_CLIENT_SECRET",
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token",
        ),
        "github": (
            "GITHUB_OAUTH_CLIENT_ID",
            "GITHUB_OAUTH_CLIENT_SECRET",
            "https://github.com/login/oauth/authorize",
            "https://github.com/login/oauth/access_token",
        ),
        "zoom": (
            "ZOOM_OAUTH_CLIENT_ID",
            "ZOOM_OAUTH_CLIENT_SECRET",
            "https://zoom.us/oauth/authorize",
            "https://zoom.us/oauth/token",
        ),
        "whatsapp": (
            "META_OAUTH_CLIENT_ID",
            "META_OAUTH_CLIENT_SECRET",
            "https://www.facebook.com/v21.0/dialog/oauth",
            "https://graph.facebook.com/v21.0/oauth/access_token",
        ),
    }
    if provider not in env:
        raise HTTPException(404, "Serviço não suportado.")
    id_key, secret_key, auth_url, token_url = env[provider]
    client_id, client_secret = (
        os.getenv(id_key, "").strip(),
        os.getenv(secret_key, "").strip(),
    )
    if not client_id or not client_secret:
        raise HTTPException(
            503,
            f"As credenciais OAuth de {provider} ainda não foram configuradas no servidor.",
        )
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "auth_url": auth_url,
        "token_url": token_url,
    }


def _save_integration_token(
    user_id: str, provider: str, token_data: dict[str, Any]
) -> None:
    cipher = _oauth_cipher()
    encrypted = cipher.encrypt(__import__("json").dumps(token_data).encode()).decode()
    with _auth_connection() as conn:
        conn.execute(
            "INSERT INTO integrations(user_id,provider,token_ciphertext,connected_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id,provider) DO UPDATE SET token_ciphertext=excluded.token_ciphertext, connected_at=excluded.connected_at",
            (user_id, provider, encrypted, int(time.time())),
        )


def _load_integration_token(user_id: str, provider: str) -> dict[str, Any] | None:
    with _auth_connection() as conn:
        row = conn.execute(
            "SELECT token_ciphertext FROM integrations WHERE user_id=? AND provider=?",
            (user_id, provider),
        ).fetchone()
    if not row:
        return None
    try:
        return __import__("json").loads(
            _oauth_cipher().decrypt(row["token_ciphertext"].encode())
        )
    except Exception as exc:
        raise HTTPException(
            503,
            "Não foi possível abrir a credencial salva; confira a chave de criptografia.",
        ) from exc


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
        conn.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)",
            (hashlib.sha256(token.encode()).hexdigest(), user_id, now + lifetime, now),
        )
    response.set_cookie(
        "jarvis_session",
        token,
        max_age=lifetime if remember else None,
        expires=now + lifetime if remember else None,
        httponly=True,
        secure=DEPLOYMENT_MODE == "online",
        samesite="lax",
        path="/",
    )


def _authenticated_user(request: Request) -> str | None:
    token = request.cookies.get("jarvis_session", "")
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    with _auth_connection() as conn:
        row = conn.execute(
            "SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>=?",
            (token_hash, now),
        ).fetchone()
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


class PreferencesInput(BaseModel):
    theme: str | None = Field(default=None, min_length=1, max_length=24)
    voice_engine: str | None = Field(default=None, pattern=r"^(browser|local)$")


THEMES = {"orbital", "violet", "emerald", "amber", "ruby", "ocean", "mono"}


class WhatsAppMessageInput(BaseModel):
    to: str = Field(min_length=8, max_length=20, pattern=r"^\+?[1-9][0-9]{7,14}$")
    text: str = Field(min_length=1, max_length=4096)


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
    public = {
        "/health",
        "/health/database",
        "/login",
        "/auth/login",
        "/auth/register",
        "/auth/logout",
        "/auth/session",
        "/oauth/callback",
    }
    if path in public or path.startswith("/assets/"):
        response = await call_next(request)
        if path in {"/login", "/auth/login", "/auth/register", "/auth/logout", "/auth/session"}:
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response
    user_id = _authenticated_user(request)
    if not user_id:
        if path == "/" or path.endswith(".html"):
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"detail": "Autenticação necessária."}, status_code=401)
    request.state.user_id = user_id
    return await call_next(request)


@app.get("/health")
def health() -> dict[str, bool]:
    # Keep Render's frequent liveness probes from waking Neon's scale-to-zero compute.
    if DEPLOYMENT_MODE == "online" and not os.getenv("DATABASE_URL", "").strip():
        raise HTTPException(503, "DATABASE_URL não configurada.")
    return {"ok": True}


@app.get("/health/database")
def database_health() -> dict[str, bool]:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise HTTPException(503, "DATABASE_URL não configurada.")
    try:
        import psycopg

        with psycopg.connect(database_url, connect_timeout=5) as conn:
            conn.execute("SELECT 1")
        return {"ok": True, "database": True}
    except Exception as exc:
        raise HTTPException(503, "Banco de dados indisponível.") from exc


@app.get("/api/external/weather")
def external_weather(
    request: Request, city: str = "Campos do Jordão"
) -> dict[str, Any]:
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
    jarvis = app.state.jarvis_instances[request.state.user_id]
    providers = jarvis._advisor._router
    provider_names = providers.names if providers else []
    return {
        "ok": True,
        "name": "JARVIS",
        "mode": DEPLOYMENT_MODE,
        "autonomy": runtime.settings.autonomy,
        "consultants_enabled": runtime.settings.consult_enabled,
        "providers": provider_names,
        "voice_available": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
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
        raise HTTPException(
            503, "A voz ElevenLabs ainda não está configurada no servidor."
        )
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb").strip()
    model_id = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2").strip()
    try:
        with httpx.Client(timeout=90.0) as client:
            result = client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers={
                    "xi-api-key": api_key,
                    "Accept": "audio/mpeg",
                    "Content-Type": "application/json",
                },
                json={
                    "text": payload.text,
                    "model_id": model_id,
                    "voice_settings": {
                        "stability": 0.48,
                        "similarity_boost": 0.82,
                        "style": 0.28,
                        "use_speaker_boost": True,
                    },
                },
            )
            if result.status_code in (401, 403):
                raise HTTPException(
                    502, "A credencial da voz foi recusada pela ElevenLabs."
                )
            if result.status_code == 429:
                raise HTTPException(503, "A cota da voz ElevenLabs foi atingida.")
            result.raise_for_status()
            audio = result.content
    except HTTPException:
        raise
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "A geração de voz demorou demais.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            502, "Não foi possível gerar o áudio pela ElevenLabs."
        ) from exc
    return RawResponse(
        content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
    )


@app.get("/api/core/system")
def system_info(request: Request) -> dict[str, Any]:
    """Read-only, best-effort host diagnostics; no process control is exposed."""
    memory: dict[str, float | None] = {
        "ram_total_mb": None,
        "ram_used_mb": None,
        "ram_percent": None,
    }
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
        "disk_total_gb": round(disk.total / (1024**3), 1),
        "disk_used_gb": round(disk.used / (1024**3), 1),
        "disk_percent": round(disk.used / disk.total * 100, 1) if disk.total else None,
    }


@app.get("/api/core/connections")
def connections(request: Request) -> dict[str, Any]:
    user_id = request.state.user_id
    items = []
    for provider, label in (
        ("google", "Gmail · Calendar · Meet"),
        ("github", "GitHub"),
        ("zoom", "Zoom"),
        ("whatsapp", "WhatsApp Business"),
    ):
        configured = all(
            os.getenv(key, "").strip()
            for key in {
                "google": ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"),
                "github": ("GITHUB_OAUTH_CLIENT_ID", "GITHUB_OAUTH_CLIENT_SECRET"),
                "zoom": ("ZOOM_OAUTH_CLIENT_ID", "ZOOM_OAUTH_CLIENT_SECRET"),
                "whatsapp": ("META_OAUTH_CLIENT_ID", "META_OAUTH_CLIENT_SECRET"),
            }[provider]
        )
        with _auth_connection() as conn:
            row = conn.execute(
                "SELECT connected_at FROM integrations WHERE user_id=? AND provider=?",
                (user_id, provider),
            ).fetchone()
        items.append(
            {
                "id": provider,
                "name": label,
                "configured": configured,
                "connected": bool(row),
                "connected_at": row["connected_at"] if row else None,
            }
        )
    return {"items": items}


@app.get("/api/core/oauth/{provider}/authorize")
def oauth_authorize(provider: str, request: Request) -> dict[str, str]:
    user_id = request.state.user_id
    cfg = _oauth_provider_config(provider)
    if not os.getenv("JARVIS_OAUTH_ENCRYPTION_KEY", "").strip():
        raise HTTPException(
            503, "O servidor ainda não tem a chave de criptografia das integrações."
        )
    state = secrets.token_urlsafe(32)
    callback = os.getenv(
        "JARVIS_OAUTH_REDIRECT_URI",
        "https://jarvis-command-center-htlc.onrender.com/oauth/callback",
    )
    scopes = {
        "google": "openid email profile https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar https://www.googleapis.com/auth/meetings.space.created https://www.googleapis.com/auth/meetings.space.readonly https://www.googleapis.com/auth/contacts.readonly https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/tasks.readonly",
        "github": "read:user user:email repo",
        "zoom": "user:read:user meeting:read:meeting meeting:write:meeting",
        "whatsapp": "email public_profile whatsapp_business_management whatsapp_business_messaging business_management",
    }[provider]
    with _auth_connection() as conn:
        conn.execute(
            "INSERT INTO oauth_states(state,user_id,provider,expires_at) VALUES(?,?,?,?)",
            (state, user_id, provider, int(time.time()) + 600),
        )
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": callback,
        "response_type": "code",
        "state": state,
    }
    if provider == "google":
        params.update({"scope": scopes, "access_type": "offline", "prompt": "consent"})
    elif provider == "github":
        params["scope"] = scopes
    elif provider == "zoom":
        params["scope"] = scopes
    else:
        params.update({"scope": scopes, "response_type": "code"})
    return {
        "authorization_url": cfg["auth_url"] + "?" + urlencode(params),
        "provider": provider,
    }


@app.get("/oauth/callback")
def oauth_callback(code: str | None = None, state: str = "", error: str | None = None):
    # The random, single-use state binds this public browser callback to the
    # authenticated JARVIS account that initiated the provider authorization.
    if not state:
        raise HTTPException(
            400, "Retorno OAuth sem state. Volte ao JARVIS e tente novamente."
        )
    with _auth_connection() as conn:
        row = conn.execute(
            "SELECT user_id,provider,expires_at FROM oauth_states WHERE state=?",
            (state,),
        ).fetchone()
        conn.execute("DELETE FROM oauth_states WHERE state=?", (state,))
    if not row or row["expires_at"] < int(time.time()):
        raise HTTPException(
            400, "Sessão OAuth inválida ou expirada. Volte ao JARVIS e tente novamente."
        )
    provider = row["provider"]
    if error:
        target = "https://srmzz3.github.io/JARVIS-Mobile/?" + urlencode(
            {"oauth_error": provider, "reason": error}
        )
        return RedirectResponse(url=target, status_code=303)
    if not code:
        raise HTTPException(400, "O provedor não retornou um código de autorização.")
    cfg = _oauth_provider_config(provider)
    callback = os.getenv(
        "JARVIS_OAUTH_REDIRECT_URI",
        "https://jarvis-command-center-htlc.onrender.com/oauth/callback",
    )
    try:
        with httpx.Client(timeout=30.0) as client:
            if provider == "github":
                result = client.post(
                    cfg["token_url"],
                    headers={"Accept": "application/json"},
                    json={
                        "client_id": cfg["client_id"],
                        "client_secret": cfg["client_secret"],
                        "code": code,
                        "redirect_uri": callback,
                    },
                )
            elif provider == "zoom":
                result = client.post(
                    cfg["token_url"],
                    auth=(cfg["client_id"], cfg["client_secret"]),
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": callback,
                    },
                )
            elif provider == "whatsapp":
                result = client.get(
                    cfg["token_url"],
                    params={
                        "client_id": cfg["client_id"],
                        "client_secret": cfg["client_secret"],
                        "code": code,
                    },
                )
            else:
                result = client.post(
                    cfg["token_url"],
                    data={
                        "client_id": cfg["client_id"],
                        "client_secret": cfg["client_secret"],
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": callback,
                    },
                )
            result.raise_for_status()
            token_data = result.json()
        if not token_data.get("access_token"):
            raise ValueError("O provedor não retornou access_token")
        if token_data.get("expires_in"):
            token_data["expires_at"] = int(time.time()) + int(token_data["expires_in"])
        _save_integration_token(row["user_id"], provider, token_data)
    except Exception as exc:
        raise HTTPException(
            502,
            f"Não foi possível concluir a conexão com {provider}: {type(exc).__name__}",
        ) from exc
    return RedirectResponse(
        url="https://srmzz3.github.io/JARVIS-Mobile/?connected=" + provider,
        status_code=303,
    )


@app.get("/api/core/search")
def web_search(request: Request, q: str, limit: int = 5) -> dict[str, Any]:
    """Run the JARVIS web-search tool with the deployment's configured engine."""
    query = q.strip()
    if not query or len(query) > 500:
        raise HTTPException(400, "Informe uma pesquisa de até 500 caracteres.")
    try:
        from openjarvis.tools.web_search import WebSearchTool

        result = WebSearchTool(max_results=max(1, min(limit, 10))).execute(query=query)
        if not result.success:
            raise HTTPException(502, str(result.content)[:500])
        return {"query": query, "results": str(result.content)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "A pesquisa na internet falhou.") from exc


@app.get("/api/core/gmail/messages")
def gmail_messages(
    request: Request, query: str = "is:unread", limit: int = 10
) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "google")
    if not token_data:
        raise HTTPException(409, "Conecte sua conta Google primeiro.")
    access = token_data.get("access_token", "")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                headers={"Authorization": f"Bearer {access}"},
                params={"q": query, "maxResults": max(1, min(limit, 30))},
            )
            response.raise_for_status()
            ids = response.json().get("messages", [])
            items = []
            for entry in ids:
                msg = client.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{entry['id']}",
                    headers={"Authorization": f"Bearer {access}"},
                    params={
                        "format": "metadata",
                        "metadataHeaders": ["From", "Subject", "Date"],
                    },
                )
                msg.raise_for_status()
                data = msg.json()
                headers = {
                    h["name"].lower(): h["value"]
                    for h in data.get("payload", {}).get("headers", [])
                }
                items.append(
                    {
                        "id": data.get("id"),
                        "from": headers.get("from", ""),
                        "subject": headers.get("subject", "(sem assunto)"),
                        "date": headers.get("date", ""),
                        "snippet": data.get("snippet", ""),
                    }
                )
        return {"items": items}
    except httpx.HTTPError as exc:
        raise HTTPException(
            502, "Falha ao consultar o Gmail; confira as permissões concedidas."
        ) from exc


@app.get("/api/core/calendar/events")
def calendar_events(request: Request, limit: int = 20) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "google")
    if not token_data:
        raise HTTPException(409, "Conecte sua conta Google primeiro.")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.get(
                "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                headers={
                    "Authorization": f"Bearer {token_data.get('access_token', '')}"
                },
                params={
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "maxResults": max(1, min(limit, 50)),
                    "timeMin": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
            )
            response.raise_for_status()
        return {
            "items": [
                {
                    "id": x.get("id"),
                    "summary": x.get("summary", "(sem título)"),
                    "start": x.get("start", {}),
                    "end": x.get("end", {}),
                    "htmlLink": x.get("htmlLink"),
                }
                for x in response.json().get("items", [])
            ]
        }
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Falha ao consultar o Google Calendar.") from exc


@app.post("/api/core/meet/create")
def create_meet_space(request: Request) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "google")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.post(
                "https://meet.googleapis.com/v2/spaces",
                headers={
                    "Authorization": f"Bearer {token_data.get('access_token', '')}",
                    "Content-Type": "application/json",
                },
                json={},
            )
            response.raise_for_status()
        data = response.json()
        return {
            "name": data.get("name"),
            "meeting_uri": data.get("meetingUri"),
            "meeting_code": data.get("meetingCode"),
        }
    except httpx.HTTPError as exc:
        raise HTTPException(
            502,
            "Não foi possível criar uma sala no Google Meet. Confira se a API Meet está ativada e autorizada.",
        ) from exc


@app.post("/api/core/whatsapp/messages")
def send_whatsapp_message(
    request: Request, payload: WhatsAppMessageInput
) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "whatsapp")
    phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not phone_id:
        raise HTTPException(
            503,
            "Configure WHATSAPP_PHONE_NUMBER_ID no servidor para ativar o envio Business.",
        )
    recipient = payload.to.lstrip("+")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.post(
                f"https://graph.facebook.com/v21.0/{phone_id}/messages",
                headers={
                    "Authorization": f"Bearer {token_data.get('access_token', '')}",
                    "Content-Type": "application/json",
                },
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": recipient,
                    "type": "text",
                    "text": {"preview_url": False, "body": payload.text},
                },
            )
            response.raise_for_status()
        data = response.json()
        return {"ok": True, "messages": data.get("messages", [])}
    except httpx.HTTPError as exc:
        raise HTTPException(
            502,
            "A Meta recusou o envio. Verifique o número, permissões e regras da WhatsApp Business Platform.",
        ) from exc


@app.get("/api/core/github/repos")
def github_repos(request: Request, limit: int = 20) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "github")
    if not token_data:
        raise HTTPException(409, "Conecte o GitHub primeiro.")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.get(
                "https://api.github.com/user/repos",
                headers={
                    "Authorization": f"Bearer {token_data.get('access_token', '')}",
                    "Accept": "application/vnd.github+json",
                },
                params={"sort": "updated", "per_page": max(1, min(limit, 50))},
            )
            response.raise_for_status()
        return {
            "items": [
                {
                    "name": x.get("full_name"),
                    "private": x.get("private"),
                    "url": x.get("html_url"),
                    "updated_at": x.get("updated_at"),
                }
                for x in response.json()
            ]
        }
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Falha ao consultar o GitHub.") from exc


@app.get("/api/core/zoom/meetings")
def zoom_meetings(request: Request, limit: int = 20) -> dict[str, Any]:
    token_data = _fresh_integration_token(request.state.user_id, "zoom")
    if not token_data:
        raise HTTPException(409, "Conecte o Zoom primeiro.")
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.get(
                "https://api.zoom.us/v2/users/me/meetings",
                headers={
                    "Authorization": f"Bearer {token_data.get('access_token', '')}"
                },
                params={"type": "upcoming", "page_size": max(1, min(limit, 50))},
            )
            response.raise_for_status()
        return {
            "items": [
                {
                    "id": x.get("id"),
                    "topic": x.get("topic"),
                    "start_time": x.get("start_time"),
                    "join_url": x.get("join_url"),
                }
                for x in response.json().get("meetings", [])
            ]
        }
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Falha ao consultar reuniões do Zoom.") from exc


@app.get("/api/core/modules")
def modules(request: Request) -> dict[str, Any]:
    """Report module availability using this account's real connection state."""
    states = {item["id"]: item for item in connections(request)["items"]}

    def state(provider: str) -> str:
        item = states[provider]
        return (
            "connected"
            if item["connected"]
            else ("available" if item["configured"] else "planned")
        )

    return {
        "items": [
            {
                "id": "core",
                "name": "Núcleo JARVIS",
                "group": "Sistema",
                "status": "online",
                "description": "Interpretação, planejamento, tarefas, permissões e memória persistente no host.",
                "detail": "Operacional no servidor que hospeda o núcleo."
                if DEPLOYMENT_MODE == "online"
                else "Operacional neste dispositivo.",
            },
            {
                "id": "computer",
                "name": "Computador",
                "group": "Sistema",
                "status": "local" if DEPLOYMENT_MODE == "local" else "unavailable",
                "description": "Ferramentas locais limitadas pelas pastas permitidas e pelo portão de permissões.",
                "detail": "Acesso controlado; ações sensíveis exigem autorização."
                if DEPLOYMENT_MODE == "local"
                else "O servidor online não tem acesso ao computador físico do usuário.",
            },
            {
                "id": "voice",
                "name": "Voz",
                "group": "Interface",
                "status": "available" if os.getenv("ELEVENLABS_API_KEY", "").strip() else "planned",
                "description": "Reconhecimento no navegador ou local, com resposta neural pela ElevenLabs.",
                "detail": "Voz neural pronta; o microfone ainda depende da permissão do navegador."
                if os.getenv("ELEVENLABS_API_KEY", "").strip()
                else "Configure ELEVENLABS_API_KEY no servidor para habilitar a resposta falada.",
            },
            {
                "id": "self_code",
                "name": "Autoinspeção de código",
                "group": "Desenvolvimento",
                "status": "available",
                "description": "Pesquisa e leitura controlada dos arquivos do próprio projeto JARVIS.",
                "detail": "Somente leitura; limitado ao checkout do projeto. Não altera arquivos nem acessa segredos.",
            },
            {
                "id": "github",
                "name": "GitHub",
                "group": "Desenvolvimento",
                "status": state("github"),
                "description": "Consultar repositórios e atividade autorizada.",
                "detail": "Conectado à conta autorizada."
                if state("github") == "connected"
                else "Configure OAuth do GitHub para ativar.",
            },
            {
                "id": "vscode",
                "name": "VS Code",
                "group": "Desenvolvimento",
                "status": "planned",
                "description": "Analisar projetos, localizar erros e auxiliar no desenvolvimento.",
                "detail": "Integração ainda não conectada ao runtime local.",
            },
            {
                "id": "gmail",
                "name": "Gmail",
                "group": "Comunicação",
                "status": state("google"),
                "description": "Consultar mensagens da caixa de entrada autorizada.",
                "detail": "Conta Google conectada."
                if state("google") == "connected"
                else "Conecte uma conta Google para ativar.",
            },
            {
                "id": "gcalendar",
                "name": "Google Calendar / Meet",
                "group": "Produtividade",
                "status": state("google"),
                "description": "Consultar agenda; permissões Google Meet solicitadas no OAuth.",
                "detail": "Agenda Google conectada."
                if state("google") == "connected"
                else "Conecte uma conta Google para ativar.",
            },
            {
                "id": "zoom",
                "name": "Zoom",
                "group": "Produtividade",
                "status": state("zoom"),
                "description": "Consultar reuniões futuras da conta autorizada.",
                "detail": "Conta Zoom conectada."
                if state("zoom") == "connected"
                else "Configure OAuth do Zoom para ativar.",
            },
            {
                "id": "whatsapp",
                "name": "WhatsApp Business",
                "group": "Comunicação",
                "status": state("whatsapp"),
                "description": "Conexão OAuth da Meta; mensageria requer Phone Number ID e webhook.",
                "detail": "Autorização Meta concluída; configure o número Business e webhook para mensageria."
                if state("whatsapp") == "connected"
                else "Configure OAuth e uma conta WhatsApp Business.",
            },
            {
                "id": "games",
                "name": "Jogos",
                "group": "Entretenimento",
                "status": "planned",
                "description": "Consultar informações e estatísticas por fontes compatíveis.",
                "detail": "Fontes externas ainda não configuradas.",
            },
            {
                "id": "internet",
                "name": "Internet",
                "group": "Pesquisa",
                "status": "available",
                "description": "Pesquisar, comparar fontes e apresentar referências.",
                "detail": "Pesquisa web integrada ao núcleo JARVIS.",
            },
            {
                "id": "weather",
                "name": "Clima",
                "group": "Informação",
                "status": "available",
                "description": "Consultar condições atuais e previsão meteorológica.",
                "detail": "Consulta integrada ao serviço Open-Meteo.",
            },
        ]
    }


@app.get("/api/core/preferences")
def get_preferences(request: Request) -> dict[str, str]:
    with _auth_connection() as conn:
        row = conn.execute(
            "SELECT theme, voice_engine FROM user_preferences WHERE user_id=?",
            (request.state.user_id,),
        ).fetchone()
    theme = str(row["theme"]) if row and row["theme"] in THEMES else "orbital"
    voice_engine = str(row["voice_engine"]) if row and row["voice_engine"] in {"browser", "local"} else "browser"
    return {"theme": theme, "voice_engine": voice_engine}


@app.put("/api/core/preferences")
def update_preferences(request: Request, payload: PreferencesInput) -> dict[str, str]:
    current = get_preferences(request)
    theme = payload.theme.strip().lower() if payload.theme is not None else current["theme"]
    voice_engine = payload.voice_engine or current["voice_engine"]
    if theme not in THEMES:
        raise HTTPException(400, "Paleta de cores inválida.")
    with _auth_connection() as conn:
        conn.execute(
            "INSERT INTO user_preferences(user_id,theme,voice_engine,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET theme=excluded.theme, voice_engine=excluded.voice_engine, updated_at=excluded.updated_at",
            (request.state.user_id, theme, voice_engine, int(time.time())),
        )
    return {"theme": theme, "voice_engine": voice_engine}


@app.get("/api/core/sessions")
def sessions(request: Request, limit: int = 50) -> dict[str, Any]:
    """List this account's recent conversations, newest first."""
    limit = max(1, min(limit, 100))
    return {"items": _user_runtime(request).history.sessions(limit)}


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
    _user_runtime(request)
    with app.state.locks[request.state.user_id]:
        response = app.state.jarvis_instances[request.state.user_id].handle(
            message, session=session
        )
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


@app.get("/auth/session")
def auth_session(request: Request) -> dict[str, Any]:
    # Safe diagnostics: never expose the cookie value, token hash, or user ID.
    # These flags distinguish a browser cookie problem from a missing DB session.
    cookie_present = bool(request.cookies.get("jarvis_session"))
    user_id = _authenticated_user(request)
    database_url = os.getenv("DATABASE_URL", "").strip()
    with _auth_connection() as conn:
        count_row = conn.execute(
            "SELECT COUNT(*) AS active_sessions FROM sessions WHERE expires_at>=?",
            (int(time.time()),),
        ).fetchone()
        active_sessions = int(count_row["active_sessions"])
        database_fingerprint = None
        if database_url:
            database_row = conn.execute("SELECT current_database() AS database_name").fetchone()
            database_name = str(database_row["database_name"])
            database_fingerprint = hashlib.sha256(database_name.encode()).hexdigest()[:12]
    return {
        "authenticated": bool(user_id),
        "cookie_present": cookie_present,
        "session_found": bool(user_id),
        "backend": "postgresql" if database_url else "local",
        "active_sessions": active_sessions,
        "database_fingerprint": database_fingerprint,
    }


@app.get("/login")
def login_page(request: Request):
    # Keep the diagnostic page visible after an API 401, even if a later
    # request happens to validate the session; otherwise /login and / can loop.
    if request.query_params.get("reason") != "session-expired" and _authenticated_user(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(WEB_DIR / "login.html")


@app.post("/auth/register")
def register(payload: RegisterInput):
    username = payload.username.strip().lower()
    user_id = uuid.uuid4().hex
    now = int(time.time())
    try:
        with _auth_connection() as conn:
            conn.execute(
                "INSERT INTO users(id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, username, _password_hash(payload.password), now),
            )
    except Exception as exc:
        if (
            not isinstance(exc, sqlite3.IntegrityError)
            and exc.__class__.__name__ != "UniqueViolation"
        ):
            raise
        raise HTTPException(409, "Esse nome de usuário já está em uso.")
    response = JSONResponse({"ok": True})
    _issue_session(response, user_id, payload.remember)
    return response


@app.post("/auth/login")
def create_login(payload: LoginInput):
    with _auth_connection() as conn:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE LOWER(username)=LOWER(?)",
            (payload.username.strip(),),
        ).fetchone()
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
            conn.execute(
                "DELETE FROM sessions WHERE token_hash=?",
                (hashlib.sha256(token.encode()).hexdigest(),),
            )
    response = JSONResponse({"ok": True})
    response.delete_cookie(
        "jarvis_session",
        path="/",
        secure=DEPLOYMENT_MODE == "online",
        httponly=True,
        samesite="lax",
    )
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
    if DEPLOYMENT_MODE == "local" and args.host not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        parser.error("No modo local, o site só pode iniciar em loopback.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
