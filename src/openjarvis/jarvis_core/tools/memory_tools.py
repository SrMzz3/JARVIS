from __future__ import annotations

from typing import Any

from openjarvis.jarvis_core.memory import Knowledge
from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.tools.base import ToolResult, require


class Remember:
    name = "remember"

    def __init__(self, knowledge: Knowledge):
        self._knowledge = knowledge

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.MEMORY, "guardar um fato dito pelo usuário", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "text")
        fact = self._knowledge.teach(args["text"], kind="taught", source="user")
        return ToolResult(True, f"Guardado (#{fact.id}): {fact.text}", {"fact_id": fact.id})


class Recall:
    name = "recall"

    def __init__(self, knowledge: Knowledge):
        self._knowledge = knowledge

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.MEMORY, "consultar conhecimento aprovado", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "query")
        facts = self._knowledge.search(args["query"], limit=5)
        if not facts:
            return ToolResult(True, "Não tenho nada confirmado sobre isso.", {"facts": []})
        lines = [f"#{f.id}: {f.text}" for f in facts]
        return ToolResult(True, "O que tenho confirmado:\n" + "\n".join(lines),
                          {"facts": [f.id for f in facts]})
