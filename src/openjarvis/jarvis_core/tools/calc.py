from __future__ import annotations

import ast
import operator
from datetime import datetime
from typing import Any, Callable

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.tools.base import ToolResult, require

BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
MAX_EXPRESSION = 200
MAX_EXPONENT = 1000
WEEKDAYS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
            "sexta-feira", "sábado", "domingo")


def evaluate(expression: str) -> float | int:
    if len(expression) > MAX_EXPRESSION:
        raise ValueError("expressão longa demais")
    return _node(ast.parse(expression.strip(), mode="eval").body)


def _node(node: ast.AST) -> float | int:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY:
        return UNARY[type(node.op)](_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        left, right = _node(node.left), _node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ValueError("expoente grande demais")
        return BINARY[type(node.op)](left, right)
    raise ValueError("expressão não permitida")


def format_number(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = f"{value:.10g}" if isinstance(value, float) else str(value)
    return text.replace(".", ",")


class Calculate:
    name = "calculate"

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "calcular uma expressão", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "expression")
        try:
            result = evaluate(args["expression"])
        except ZeroDivisionError:
            return ToolResult(False, "Divisão por zero.")
        except (ValueError, SyntaxError, OverflowError) as err:
            return ToolResult(False, f"Não consegui calcular: {err}.")
        label = args.get("label") or args["expression"].strip()
        return ToolResult(True, f"{label} = {format_number(result)}",
                          {"value": result})


class TimeNow:
    name = "time_now"

    def __init__(self, clock: Callable[[], datetime] = datetime.now):
        self._clock = clock

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "consultar o relógio", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        now = self._clock()
        text = (f"Agora são {now:%H:%M} de {now:%d/%m/%Y}, "
                f"{WEEKDAYS[now.weekday()]}.")
        return ToolResult(True, text, {"iso": now.isoformat(timespec="seconds")})
