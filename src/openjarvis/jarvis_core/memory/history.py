from __future__ import annotations

import time
from dataclasses import dataclass

from openjarvis.jarvis_core.memory.db import Database


@dataclass(frozen=True)
class Entry:
    id: int
    ts: float
    session: str
    role: str
    text: str


class History:
    def __init__(self, db: Database):
        self._db = db

    def append(self, session: str, role: str, text: str) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO history (ts, session, role, text) VALUES (?, ?, ?, ?)",
                (time.time(), session, role, text),
            )
            return cur.lastrowid

    def recent(self, session: str, limit: int = 20) -> list[Entry]:
        rows = self._db.query(
            "SELECT * FROM history WHERE session = ? ORDER BY id DESC LIMIT ?",
            (session, limit),
        )
        return [Entry(**dict(r)) for r in reversed(rows)]

    def clear(self, session: str | None = None) -> None:
        with self._db.transaction() as conn:
            if session is None:
                conn.execute("DELETE FROM history")
            else:
                conn.execute("DELETE FROM history WHERE session = ?", (session,))
