from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from openjarvis.jarvis_core.memory import Step, Task
from openjarvis.jarvis_core.permissions import Action
from openjarvis.jarvis_core.runtime import Runtime
from openjarvis.jarvis_core.tools import Tool, ToolResult


@dataclass(frozen=True)
class Outcome:
    task: Task
    ok: bool
    message: str


class Executor:
    def __init__(self, runtime: Runtime, tools: Mapping[str, Tool], max_attempts: int = 2):
        self._rt = runtime
        self._tools = tools
        self._max_attempts = max_attempts

    def run(self, task_id: str) -> Outcome:
        store = self._rt.tasks
        store.set_status(task_id, "running")
        try:
            failure = self._drive(task_id)
        except KeyboardInterrupt:
            self._pause(task_id)
            raise
        task = store.require(task_id)
        if failure is None:
            store.set_status(task_id, "done")
            return Outcome(store.require(task_id), True, _message(task.steps[-1]) if task.steps else "")
        store.set_status(task_id, "failed", error=failure)
        return Outcome(store.require(task_id), False, failure)

    def resume(self) -> list[Outcome]:
        self._rt.tasks.recover()
        return [self.run(task.id) for task in self._rt.tasks.resumable()]

    def _drive(self, task_id: str) -> str | None:
        store, approved = self._rt.tasks, set()
        while (step := store.next_step(task_id)) is not None:
            failure = self._attempt(task_id, step, approved)
            if failure:
                return failure
        blocked = next((s for s in store.require(task_id).steps if s.status == "failed"), None)
        return _message(blocked) if blocked else None

    def _attempt(self, task_id: str, step: Step, approved: set[int]) -> str | None:
        store = self._rt.tasks
        tool = self._tools.get(step.tool)
        if tool is None:
            return self._fail(task_id, step, f"Não conheço a ferramenta {step.tool}.")
        try:
            args = self._resolve(task_id, step.args)
            action = tool.action(args)
        except ValueError as err:
            return self._fail(task_id, step, f"Pedido inválido: {err}.")
        if step.idx not in approved:
            verdict = self._rt.gate.check(action)
            if not verdict.allowed:
                return self._fail(task_id, step, f"Ação negada: {verdict.reason}.", denied=True)
            approved.add(step.idx)
        store.start_step(task_id, step.idx)
        result = self._invoke(tool, args)
        if result.ok:
            store.finish_step(task_id, step.idx, True, {"message": result.message, **result.data})
            return None
        if result.retryable and step.attempts + 1 < self._max_attempts:
            store.reset_step(task_id, step.idx)
            return None
        return self._fail(task_id, step, result.message, data=result.data)

    def _invoke(self, tool: Tool, args: dict[str, Any]) -> ToolResult:
        try:
            return tool.run(args)
        except Exception as err:
            return ToolResult(False, f"Erro interno em {tool.name}: {type(err).__name__}.")

    def _fail(self, task_id: str, step: Step, message: str, denied: bool = False, data: dict | None = None) -> str:
        payload = {"message": message, "denied": denied, **(data or {})}
        self._rt.tasks.start_step(task_id, step.idx)
        self._rt.tasks.finish_step(task_id, step.idx, False, payload)
        return message

    def _resolve(self, task_id: str, args: dict[str, Any]) -> dict[str, Any]:
        steps = self._rt.tasks.require(task_id).steps
        resolved = {}
        for key, value in args.items():
            if isinstance(value, dict) and "$step" in value:
                previous = steps[value["$step"]].result or {}
                if value["key"] not in previous:
                    raise ValueError(f"o passo anterior não produziu '{value['key']}'")
                value = previous[value["key"]]
            resolved[key] = value
        return resolved

    def _pause(self, task_id: str) -> None:
        store = self._rt.tasks
        for step in store.require(task_id).steps:
            if step.status == "running":
                store.reset_step(task_id, step.idx)
        store.set_status(task_id, "paused")


def _message(step: Step | None) -> str:
    if step is None or not isinstance(step.result, dict):
        return ""
    return str(step.result.get("message", ""))
