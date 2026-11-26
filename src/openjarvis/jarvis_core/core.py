from __future__ import annotations

from typing import Mapping

from openjarvis.jarvis_core.advisor import NEEDS_HELP, Advisor
from openjarvis.jarvis_core.executor import Executor, Outcome
from openjarvis.jarvis_core.planner import Clarification, Plan, plan
from openjarvis.jarvis_core.reasoning import parse
from openjarvis.jarvis_core.response import Response
from openjarvis.jarvis_core.runtime import Runtime
from openjarvis.jarvis_core.tools import Tool, build_tools

__all__ = ["Jarvis", "NEEDS_HELP", "Response"]


class Jarvis:
    def __init__(self, runtime: Runtime, tools: Mapping[str, Tool] | None = None,
                 advisor: Advisor | None = None):
        self._rt = runtime
        self._executor = Executor(runtime, tools or build_tools(runtime))
        self._advisor = advisor or Advisor(runtime)

    def handle(self, text: str, session: str = "default") -> Response:
        self._rt.history.append(session, "user", text)
        response = self._respond(text)
        self._rt.history.append(session, "jarvis", response.text)
        return response

    def resume(self) -> list[Response]:
        return [_from_outcome(o) for o in self._executor.resume()]

    def _respond(self, text: str) -> Response:
        intent = parse(text)
        if intent.name == "resume":
            return self._resume_response()
        outline = plan(intent)
        if isinstance(outline, Clarification):
            return Response("clarify", outline.question)
        if not isinstance(outline, Plan):
            return self._advisor.help(text)
        task = self._rt.tasks.create(outline.goal, outline.steps)
        return _from_outcome(self._executor.run(task.id))

    def _resume_response(self) -> Response:
        outcomes = self._executor.resume()
        if not outcomes:
            return Response("info", "Não há tarefas para retomar.")
        lines = [f"{o.task.goal}: {o.message}" for o in outcomes]
        kind = "done" if all(o.ok for o in outcomes) else "failed"
        return Response(kind, "\n".join(lines), outcomes[-1].task.id)


def _from_outcome(outcome: Outcome) -> Response:
    return Response("done" if outcome.ok else "failed", outcome.message, outcome.task.id)
