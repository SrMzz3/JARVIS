from __future__ import annotations

from typing import Callable, Protocol

from openjarvis.jarvis_core.permissions.policy import Action


class Approver(Protocol):
    def approve(self, action: Action, reason: str) -> bool: ...


class DenyAll:
    def approve(self, action: Action, reason: str) -> bool:
        return False


class TerminalApprover:
    YES = ("s", "sim", "y", "yes")

    def __init__(self, ask: Callable[[str], str] = input):
        self._ask = ask

    def approve(self, action: Action, reason: str) -> bool:
        targets = ", ".join(str(p) for p in action.paths) or "-"
        prompt = (
            f"\n[autorização] {action.description}\n"
            f"  risco: {action.risk.value} | ferramenta: {action.tool or '-'} | alvo: {targets}\n"
            f"  motivo: {reason}\nPermitir? [s/N] "
        )
        try:
            return self._ask(prompt).strip().casefold() in self.YES
        except (EOFError, KeyboardInterrupt):
            return False
