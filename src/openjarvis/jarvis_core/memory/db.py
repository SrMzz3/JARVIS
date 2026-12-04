from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    norm TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    reviewed_at REAL,
    UNIQUE (kind, norm)
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    session TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS task_steps (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    description TEXT NOT NULL,
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    PRIMARY KEY (task_id, idx)
);
CREATE TABLE IF NOT EXISTS provider_usage (
    provider TEXT NOT NULL,
    day TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, day)
);
CREATE TABLE IF NOT EXISTS provider_state (
    provider TEXT PRIMARY KEY,
    blocked_until REAL NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS consultations (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    reason TEXT NOT NULL,
    provider TEXT NOT NULL,
    ok INTEGER NOT NULL,
    detail TEXT NOT NULL,
    question TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    risk TEXT NOT NULL,
    tool TEXT NOT NULL,
    target TEXT NOT NULL,
    verdict TEXT NOT NULL,
    allowed INTEGER NOT NULL,
    reason TEXT NOT NULL
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts
USING fts5(text, tokenize = 'unicode61 remove_diacritics 2');
"""


def postgres_schema_for_path(path: Path | str) -> str:
    owner = Path(path).parent.name or "default"
    return "jarvis_u_" + hashlib.sha256(owner.encode()).hexdigest()[:24]


class _PostgresConnection:
    """Small DB-API compatibility layer for qmark SQL and pooled connections."""
    def __init__(self, connection, schema: str):
        self.raw = connection
        self.schema = schema

    @staticmethod
    def _sql(sql: str) -> str:
        return sql.replace("?", "%s")

    def execute(self, sql: str, params: tuple = ()):
        # SET LOCAL is transaction-scoped, so it also works with Neon/PgBouncer
        # transaction pooling instead of relying on sticky session state.
        self.raw.execute(f'SET LOCAL search_path TO "{self.schema}"')
        return self.raw.execute(self._sql(sql), params)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge (
    id BIGSERIAL PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL,
    norm TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL,
    reviewed_at DOUBLE PRECISION, UNIQUE (kind, norm)
);
CREATE TABLE IF NOT EXISTS history (
    id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION NOT NULL,
    session TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_session_id ON history(session, id DESC);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL, error TEXT,
    created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS task_steps (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL, description TEXT NOT NULL, tool TEXT NOT NULL,
    args_json TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0, updated_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (task_id, idx)
);
CREATE TABLE IF NOT EXISTS provider_usage (
    provider TEXT NOT NULL, day TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, day)
);
CREATE TABLE IF NOT EXISTS provider_state (
    provider TEXT PRIMARY KEY, blocked_until DOUBLE PRECISION NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '', failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS consultations (
    id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION NOT NULL, reason TEXT NOT NULL,
    provider TEXT NOT NULL, ok INTEGER NOT NULL, detail TEXT NOT NULL, question TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION NOT NULL, risk TEXT NOT NULL,
    tool TEXT NOT NULL, target TEXT NOT NULL, verdict TEXT NOT NULL,
    allowed INTEGER NOT NULL, reason TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self.is_postgres = bool(os.getenv("DATABASE_URL", "").strip())
        if not self.is_postgres and os.getenv("JARVIS_DEPLOYMENT", "local").strip().lower() == "online":
            raise RuntimeError("DATABASE_URL é obrigatória no modo online; não use SQLite efêmero em produção.")
        if self.is_postgres:
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:
                raise RuntimeError("DATABASE_URL está configurada, mas psycopg não está instalado.") from exc
            self._raw = psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, row_factory=dict_row)
            # Every account receives a separate PostgreSQL schema in the same shared database.
            schema = postgres_schema_for_path(self.path)
            if not re.fullmatch(r"[a-z0-9_]+", schema):
                raise RuntimeError("Nome de schema PostgreSQL inválido.")
            self._raw.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            self._raw.execute(f'SET search_path TO "{schema}"')
            for statement in POSTGRES_SCHEMA.split(";"):
                if statement.strip():
                    self._raw.execute(statement)
            self._raw.commit()
            self._conn = _PostgresConnection(self._raw, schema)
            self.has_fts = False
        else:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA)
            self.has_fts = self._init_fts()

    def _init_fts(self) -> bool:
        try:
            self._conn.executescript(FTS_SCHEMA)
            return True
        except sqlite3.OperationalError:
            return False

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def query(self, sql: str, params: tuple = ()) -> list:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            if self.is_postgres:
                self._conn.commit()
            return rows

    def close(self) -> None:
        with self._lock:
            self._conn.close()
