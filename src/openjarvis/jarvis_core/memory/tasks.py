from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from openjarvis.jarvis_core.memory.db import Database

RESUMABLE = ("pending", "paused", "interrupted")


@dataclass(frozen=True)
class StepSpec:
    description: str
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    idx: int
    description: str
    tool: str
    args: dict[str, Any]
    status: str
    result: Any
    attempts: int


@dataclass(frozen=True)
class Task:
    id: str
    goal: str
    status: str
    error: str | None
    steps: tuple[Step, ...]
    created_at: float
    updated_at: float


class TaskStore:
    def __init__(self, db: Database):
        self._db = db

    def create(self, goal: str, steps: Iterable[StepSpec]) -> Task:
        task_id, now = uuid.uuid4().hex[:12], time.time()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO tasks (id, goal, status, created_at, updated_at)"
                " VALUES (?, ?, 'pending', ?, ?)",
                (task_id, goal, now, now),
            )
            for idx, spec in enumerate(steps):
                conn.execute(
                    "INSERT INTO task_steps (task_id, idx, description, tool, args_json,"
                    " status, updated_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                    (task_id, idx, spec.description, spec.tool, json.dumps(spec.args), now),
                )
        return self.require(task_id)

    def get(self, task_id: str) -> Task | None:
        rows = self._db.query("SELECT * FROM tasks WHERE id=?", (task_id,))
        return self._load(rows[0]) if rows else None

    def require(self, task_id: str) -> Task:
        task = self.get(task_id)
        if task is None:
            raise KeyError(f"no task with id {task_id}")
        return task

    def list(self, status: str | None = None) -> list[Task]:
        if status:
            rows = self._db.query(
                "SELECT * FROM tasks WHERE status=? ORDER BY created_at", (status,)
            )
        else:
            rows = self._db.query("SELECT * FROM tasks ORDER BY created_at")
        return [self._load(r) for r in rows]

    def resumable(self) -> list[Task]:
        marks = ",".join("?" for _ in RESUMABLE)
        rows = self._db.query(
            f"SELECT * FROM tasks WHERE status IN ({marks}) ORDER BY created_at", RESUMABLE
        )
        return [self._load(r) for r in rows]

    def set_status(self, task_id: str, status: str, error: str | None = None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE tasks SET status=?, error=?, updated_at=? WHERE id=?",
                (status, error, time.time(), task_id),
            )

    def next_step(self, task_id: str) -> Step | None:
        for step in self.require(task_id).steps:
            if step.status == "pending":
                return step
            if step.status not in ("done", "skipped"):
                return None
        return None

    def start_step(self, task_id: str, idx: int) -> None:
        self._update_step(task_id, idx, "running", None, bump=True)

    def finish_step(self, task_id: str, idx: int, ok: bool, result: Any = None) -> None:
        self._update_step(task_id, idx, "done" if ok else "failed", result)

    def reset_step(self, task_id: str, idx: int) -> None:
        self._update_step(task_id, idx, "pending", None)

    def recover(self) -> list[str]:
        now = time.time()
        with self._db.transaction() as conn:
            ids = [r["id"] for r in conn.execute("SELECT id FROM tasks WHERE status='running'")]
            conn.execute(
                "UPDATE tasks SET status='interrupted', updated_at=? WHERE status='running'",
                (now,),
            )
            conn.execute(
                "UPDATE task_steps SET status='pending', updated_at=? WHERE status='running'",
                (now,),
            )
        return ids

    def _update_step(self, task_id: str, idx: int, status: str, result: Any, bump: bool = False) -> None:
        with self._db.transaction() as conn:
            updated = conn.execute(
                "UPDATE task_steps SET status=?, result_json=?, updated_at=?,"
                " attempts = attempts + ? WHERE task_id=? AND idx=?",
                (status, json.dumps(result, default=str), time.time(), int(bump), task_id, idx),
            ).rowcount
        if not updated:
            raise KeyError(f"no step {idx} in task {task_id}")

    def _load(self, row) -> Task:
        step_rows = self._db.query(
            "SELECT * FROM task_steps WHERE task_id=? ORDER BY idx", (row["id"],)
        )
        steps = tuple(
            Step(
                idx=s["idx"], description=s["description"], tool=s["tool"],
                args=json.loads(s["args_json"]), status=s["status"],
                result=json.loads(s["result_json"]) if s["result_json"] else None,
                attempts=s["attempts"],
            )
            for s in step_rows
        )
        return Task(
            id=row["id"], goal=row["goal"], status=row["status"], error=row["error"],
            steps=steps, created_at=row["created_at"], updated_at=row["updated_at"],
        )
