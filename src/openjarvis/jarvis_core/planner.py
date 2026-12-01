from __future__ import annotations

from dataclasses import dataclass

from openjarvis.jarvis_core.memory import StepSpec
from openjarvis.jarvis_core.reasoning import Intent

QUESTIONS = {
    "name": "Qual arquivo?",
    "target": "Para qual formato devo converter?",
    "text": "O que devo guardar?",
    "query": "Sobre o que você quer saber?",
    "expression": "Qual conta devo fazer?",
}
FILE_TOOLS = {"open_file": "open_file", "present": "present", "convert": "convert"}


@dataclass(frozen=True)
class Plan:
    goal: str
    steps: tuple[StepSpec, ...]


@dataclass(frozen=True)
class Clarification:
    question: str


def ref(step: int, key: str) -> dict:
    return {"$step": step, "key": key}


def plan(intent: Intent) -> Plan | Clarification | None:
    if not intent.known or intent.name == "resume":
        return None
    if intent.missing:
        return Clarification(QUESTIONS[intent.missing[0]])
    slots, goal = intent.slots, intent.raw
    if intent.name in FILE_TOOLS:
        return Plan(goal, _file_steps(intent))
    simple = {
        "calculate": StepSpec("calcular", "calculate", {"expression": slots.get("expression"), "label": slots.get("label")}),
        "time_now": StepSpec("consultar o relógio", "time_now"),
        "list_files": StepSpec("listar arquivos", "list_files", {"path": slots.get("path")}),
        "find_file": StepSpec("procurar o arquivo", "find_file", {"name": slots.get("name")}),
        "search_own_code": StepSpec("pesquisar no próprio código", "search_own_code", {"query": slots.get("query")}),
        "read_own_code": StepSpec("ler arquivo do próprio código", "read_own_code", {"path": slots.get("name")}),
        "remember": StepSpec("guardar o fato", "remember", {"text": slots.get("text")}),
        "recall": StepSpec("consultar a memória", "recall", {"query": slots.get("query")}),
    }
    step = simple.get(intent.name)
    return Plan(goal, (step,)) if step else None


def _file_steps(intent: Intent) -> tuple[StepSpec, ...]:
    tool = FILE_TOOLS[intent.name]
    extra = {"target": intent.slots["target"]} if intent.name == "convert" else {}
    name = intent.slots["name"]
    if "/" in name or name.startswith("~"):
        return (StepSpec(f"executar {tool}", tool, {"path": name, **extra}),)
    return (
        StepSpec("localizar o arquivo", "find_file", {"name": name}),
        StepSpec(f"executar {tool}", tool, {"path": ref(0, "path"), **extra}),
    )
