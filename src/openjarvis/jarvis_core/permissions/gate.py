from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from openjarvis.jarvis_core.permissions.approvals import Approver
from openjarvis.jarvis_core.permissions.audit import AuditLog
from openjarvis.jarvis_core.permissions.policy import Action, Policy, Risk, Verdict


@dataclass(frozen=True)
class GateResult:
    allowed: bool
    reason: str


class Gate:
    def __init__(self, policy: Policy, approver: Approver, audit: AuditLog):
        self._policy = policy
        self._approver = approver
        self._audit = audit

    def check(self, action: Action) -> GateResult:
        decision = self._policy.evaluate(action)
        if decision.verdict is Verdict.ALLOW:
            allowed = True
        elif decision.verdict is Verdict.ASK:
            allowed = self._ask(action, decision.reason)
        else:
            allowed = False
        self._audit.record(action, decision, allowed)
        return GateResult(allowed, decision.reason)

    def confirm_callback(self) -> Callable[[str], bool]:
        def confirm(prompt: str) -> bool:
            return self.check(Action(Risk.SYSTEM, prompt, tool="executor")).allowed

        return confirm

    def _ask(self, action: Action, reason: str) -> bool:
        try:
            return bool(self._approver.approve(action, reason))
        except Exception:
            return False
