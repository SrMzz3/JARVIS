from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from openjarvis.jarvis_core.memory.db import Database


@dataclass(frozen=True)
class Block:
    until: float
    reason: str


class Ledger:
    def __init__(self, db: Database, clock: Callable[[], float] = time.time):
        self._db = db
        self._clock = clock

    def today(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(self._clock()))

    def used_today(self, provider: str) -> int:
        rows = self._db.query(
            "SELECT requests FROM provider_usage WHERE provider=? AND day=?",
            (provider, self.today()),
        )
        return rows[0]["requests"] if rows else 0

    def record_request(self, provider: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO provider_usage (provider, day, requests) VALUES (?, ?, 1)"
                " ON CONFLICT(provider, day) DO UPDATE SET requests = requests + 1",
                (provider, self.today()),
            )

    def blocked(self, provider: str) -> Block | None:
        rows = self._db.query(
            "SELECT blocked_until, reason FROM provider_state WHERE provider=?", (provider,)
        )
        if rows and rows[0]["blocked_until"] > self._clock():
            return Block(rows[0]["blocked_until"], rows[0]["reason"])
        return None

    def block(self, provider: str, seconds: float, reason: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO provider_state (provider, blocked_until, reason) VALUES (?, ?, ?)"
                " ON CONFLICT(provider) DO UPDATE SET blocked_until=excluded.blocked_until,"
                " reason=excluded.reason",
                (provider, self._clock() + seconds, reason),
            )

    def register_failure(self, provider: str) -> int:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO provider_state (provider, failures) VALUES (?, 1)"
                " ON CONFLICT(provider) DO UPDATE SET failures = failures + 1",
                (provider,),
            )
        return self._db.query("SELECT failures FROM provider_state WHERE provider=?", (provider,))[0]["failures"]

    def clear_failures(self, provider: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE provider_state SET failures=0 WHERE provider=? AND failures != 0", (provider,)
            )

    def log_consultation(self, reason: str, provider: str, ok: bool, detail: str, question: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO consultations (ts, reason, provider, ok, detail, question)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (self._clock(), reason, provider, int(ok), detail[:200], question[:200]),
            )

    def consultations(self, limit: int = 50) -> list[dict]:
        rows = self._db.query("SELECT * FROM consultations ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]
