"""Local-first web interface for the authorial Jarvis Core.

The server binds to loopback by default. Do not expose it to a LAN or the
Internet without adding authentication and transport security.
"""
from __future__ import annotations

import argparse
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from openjarvis.jarvis_core.assemble import build_jarvis
from openjarvis.jarvis_core.runtime import open_runtime

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = PROJECT_ROOT / "web"
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_started_at = time.time()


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
    description="Local web interface for the shared Jarvis Core runtime.",
    lifespan=lifespan,
)


@app.get("/api/core/status")
def status() -> dict[str, Any]:
    runtime = app.state.runtime
    return {
        "ok": True,
        "name": "JARVIS",
        "mode": "local",
        "autonomy": runtime.settings.autonomy,
        "consultants_enabled": runtime.settings.consult_enabled,
        "uptime_seconds": int(time.time() - _started_at),
        "tasks_total": len(runtime.tasks.list()),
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


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local JARVIS website.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Por segurança, o site só pode iniciar em loopback nesta versão.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
