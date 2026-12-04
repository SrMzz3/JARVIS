from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass

from openjarvis.jarvis_core.memory.db import Database

KINDS = ("preference", "taught", "research")
APPROVED, PROPOSED, REJECTED = "approved", "proposed", "rejected"


@dataclass(frozen=True)
class Fact:
    id: int
    kind: str
    text: str
    source: str
    status: str
    created_at: float
    updated_at: float
    reviewed_at: float | None


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


class Knowledge:
    def __init__(self, db: Database):
        self._db = db

    def teach(self, text: str, kind: str = "taught", source: str = "user") -> Fact:
        return self._store(text, kind, source, APPROVED)

    def propose(self, text: str, kind: str = "research", source: str = "") -> Fact:
        return self._store(text, kind, source, PROPOSED)

    def approve(self, fact_id: int) -> Fact:
        return self._review(fact_id, APPROVED)

    def reject(self, fact_id: int) -> Fact:
        return self._review(fact_id, REJECTED)

    def correct(self, fact_id: int, text: str) -> Fact:
        text = self._clean(text)
        fact = self._require(fact_id)
        now = time.time()
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    "UPDATE knowledge SET text=?, norm=?, status=?, updated_at=?,"
                    " reviewed_at=? WHERE id=?",
                    (text, normalize(text), APPROVED, now, now, fact.id),
                )
                self._fts_replace(conn, fact.id, text)
        except sqlite3.IntegrityError:
            raise ValueError("another fact with this text already exists") from None
        return self._require(fact_id)

    def forget(self, fact_id: int) -> bool:
        with self._db.transaction() as conn:
            deleted = conn.execute("DELETE FROM knowledge WHERE id=?", (fact_id,)).rowcount
            if deleted and self._db.has_fts:
                conn.execute("DELETE FROM knowledge_fts WHERE rowid=?", (fact_id,))
        return bool(deleted)

    def get(self, fact_id: int) -> Fact | None:
        rows = self._db.query("SELECT * FROM knowledge WHERE id=?", (fact_id,))
        return _fact(rows[0]) if rows else None

    def list(self, status: str | None = None, kind: str | None = None) -> list[Fact]:
        sql, params = "SELECT * FROM knowledge WHERE 1=1", []
        if status:
            sql, params = sql + " AND status=?", params + [status]
        if kind:
            sql, params = sql + " AND kind=?", params + [kind]
        return [_fact(r) for r in self._db.query(sql + " ORDER BY id", tuple(params))]

    def search(
        self, query: str, limit: int = 5, include_unapproved: bool = False
    ) -> list[Fact]:
        tokens = re.findall(r"\w+", query, re.UNICODE)
        if not tokens:
            return []
        status_sql = "k.status != 'rejected'" if include_unapproved else "k.status = 'approved'"
        if self._db.has_fts:
            match = " OR ".join(f'"{t}"' for t in tokens)
            rows = self._db.query(
                "SELECT k.* FROM knowledge_fts f JOIN knowledge k ON k.id = f.rowid"
                f" WHERE knowledge_fts MATCH ? AND {status_sql}"
                " ORDER BY bm25(knowledge_fts) LIMIT ?",
                (match, limit),
            )
        else:
            like = " OR ".join("k.norm LIKE ?" for _ in tokens)
            rows = self._db.query(
                f"SELECT k.* FROM knowledge k WHERE ({like}) AND {status_sql}"
                " ORDER BY k.updated_at DESC LIMIT ?",
                tuple(f"%{t.casefold()}%" for t in tokens) + (limit,),
            )
        return [_fact(r) for r in rows]

    def _store(self, text: str, kind: str, source: str, status: str) -> Fact:
        text = self._clean(text)
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
        norm, now = normalize(text), time.time()
        existing = self._db.query(
            "SELECT * FROM knowledge WHERE kind=? AND norm=?", (kind, norm)
        )
        if existing:
            fact = _fact(existing[0])
            if status == APPROVED and fact.status != APPROVED:
                return self._review(fact.id, APPROVED)
            return fact
        with self._db.transaction() as conn:
            sql = ("INSERT INTO knowledge (kind, text, norm, source, status, created_at,"
                   " updated_at, reviewed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
            params = (kind, text, norm, source, status, now, now,
                      now if status == APPROVED else None)
            cursor = conn.execute(sql + (" RETURNING id" if self._db.is_postgres else ""), params)
            fact_id = cursor.fetchone()["id"] if self._db.is_postgres else cursor.lastrowid
            self._fts_replace(conn, fact_id, text)
        return self._require(fact_id)

    def _review(self, fact_id: int, status: str) -> Fact:
        self._require(fact_id)
        now = time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE knowledge SET status=?, updated_at=?, reviewed_at=? WHERE id=?",
                (status, now, now, fact_id),
            )
        return self._require(fact_id)

    def _fts_replace(self, conn: sqlite3.Connection, fact_id: int, text: str) -> None:
        if not self._db.has_fts:
            return
        conn.execute("DELETE FROM knowledge_fts WHERE rowid=?", (fact_id,))
        conn.execute("INSERT INTO knowledge_fts (rowid, text) VALUES (?, ?)", (fact_id, text))

    def _require(self, fact_id: int) -> Fact:
        fact = self.get(fact_id)
        if fact is None:
            raise KeyError(f"no fact with id {fact_id}")
        return fact

    @staticmethod
    def _clean(text: str) -> str:
        text = " ".join(text.split())
        if not text:
            raise ValueError("text must not be empty")
        return text


def _fact(row: sqlite3.Row) -> Fact:
    return Fact(
        id=row["id"], kind=row["kind"], text=row["text"], source=row["source"],
        status=row["status"], created_at=row["created_at"],
        updated_at=row["updated_at"], reviewed_at=row["reviewed_at"],
    )
