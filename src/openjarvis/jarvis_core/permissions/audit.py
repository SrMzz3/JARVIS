from __future__ import annotations

import time
from dataclasses import dataclass

from openjarvis.jarvis_core.memory.db import Database
from openjarvis.jarvis_core.permissions.policy import Action, Decision


@dataclass(frozen=True)
class AuditEntry:
    ts: float
    risk: str
    tool: str
    target: str
    verdict: str
    allowed: bool
    reason: str


class AuditLog:
    def __init__(self, db: Database):
        self._db = db

    def record(self, action: Action, decision: Decision, allowed: bool) -> None:
        target = ", ".join(str(p) for p in action.paths) or action.description
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO audit (ts, risk, tool, target, verdict, allowed, reason)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (time.time(), action.risk.value, action.tool, target[:500],
                 decision.verdict.value, int(allowed), decision.reason),
            )

    def recent(self, limit: int = 50) -> list[AuditEntry]:
        rows = self._db.query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [
            AuditEntry(r["ts"], r["risk"], r["tool"], r["target"], r["verdict"],
                       bool(r["allowed"]), r["reason"])
            for r in rows
        ]
