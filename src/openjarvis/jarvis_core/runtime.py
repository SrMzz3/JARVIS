from __future__ import annotations

from dataclasses import dataclass

from openjarvis.jarvis_core.memory import Database, History, Knowledge, TaskStore
from openjarvis.jarvis_core.permissions import (
    Approver,
    AuditLog,
    DenyAll,
    Gate,
    Policy,
)
from openjarvis.jarvis_core.permissions.policy import default_protected
from openjarvis.jarvis_core.settings import Settings, load_settings
from pathlib import Path


@dataclass
class Runtime:
    settings: Settings
    db: Database
    knowledge: Knowledge
    history: History
    tasks: TaskStore
    gate: Gate
    audit: AuditLog

    def close(self) -> None:
        self.db.close()


def open_runtime(settings: Settings | None = None, approver: Approver | None = None) -> Runtime:
    settings = settings or load_settings()
    db = Database(settings.db_path)
    audit = AuditLog(db)
    policy = Policy(
        allowed_dirs=settings.allowed_dirs,
        autonomy=settings.autonomy,
        protected=default_protected(Path.home(), settings.home),
    )
    return Runtime(
        settings=settings,
        db=db,
        knowledge=Knowledge(db),
        history=History(db),
        tasks=TaskStore(db),
        gate=Gate(policy, approver or DenyAll(), audit),
        audit=audit,
    )
