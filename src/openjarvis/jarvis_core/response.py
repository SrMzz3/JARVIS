from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Response:
    kind: str
    text: str
    task_id: str | None = None
