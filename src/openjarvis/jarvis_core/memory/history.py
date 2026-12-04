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
            sql = "INSERT INTO history (ts, session, role, text) VALUES (?, ?, ?, ?)"
            if self._db.is_postgres:
                sql += " RETURNING id"
                return conn.execute(sql, (time.time(), session, role, text)).fetchone()["id"]
            cur = conn.execute(sql, (time.time(), session, role, text))
            return cur.lastrowid

    def recent(self, session: str, limit: int = 20) -> list[Entry]:
        rows = self._db.query(
            "SELECT * FROM history WHERE session = ? ORDER BY id DESC LIMIT ?",
            (session, limit),
        )
        return [Entry(**dict(r)) for r in reversed(rows)]

    def sessions(self, limit: int = 50) -> list[dict[str, object]]:
        """Return recent conversation sessions with a compact preview."""
        rows = self._db.query(
            """SELECT session, MAX(id) AS last_id, MAX(ts) AS updated_at,
                      (SELECT text FROM history h2 WHERE h2.session=h.session
                       ORDER BY id DESC LIMIT 1) AS preview,
                      COUNT(*) AS messages
               FROM history h GROUP BY session ORDER BY last_id DESC LIMIT ?""",
            (max(1, min(limit, 100)),),
        )
        return [dict(row) for row in rows]

    def clear(self, session: str | None = None) -> None:
        with self._db.transaction() as conn:
            if session is None:
                conn.execute("DELETE FROM history")
            else:
                conn.execute("DELETE FROM history WHERE session = ?", (session,))
