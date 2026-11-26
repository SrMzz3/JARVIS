from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Protocol

from openjarvis.jarvis_core.permissions import Action


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    retryable: bool = False


class Tool(Protocol):
    name: str

    def action(self, args: dict[str, Any]) -> Action: ...

    def run(self, args: dict[str, Any]) -> ToolResult: ...


class Runner:
    def which(self, program: str) -> str | None:
        return shutil.which(program)

    def run(self, argv: list[str], timeout: float) -> tuple[int, str]:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL
        )
        return done.returncode, (done.stderr or done.stdout).strip()

    def spawn(self, argv: list[str]) -> None:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def require(args: dict[str, Any], *keys: str) -> None:
    missing = [k for k in keys if not args.get(k)]
    if missing:
        raise ValueError(f"missing argument: {', '.join(missing)}")
