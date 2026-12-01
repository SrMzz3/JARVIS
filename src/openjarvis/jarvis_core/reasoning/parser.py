from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from openjarvis.jarvis_core.reasoning import slots
from openjarvis.jarvis_core.reasoning.intent import Intent, fold

NUMBER = r"\d+(?:[.,]\d+)?"
WORD_OPERATORS = (
    (r"\bvezes\b|\btimes\b|\bmultiplicado por\b", "*"),
    (r"\bmais\b|\bplus\b", "+"),
    (r"\bmenos\b|\bminus\b", "-"),
    (r"\bdividido por\b|\bdivided by\b", "/"),
    (r"\belevado a\b|\bto the power of\b", "**"),
)
EXPRESSION_CHARS = re.compile(r"^[\d\s+\-*/().]+$")
SENTENCE_END = re.compile(r"[?!.]+$")


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern
    extract: Callable[[str, str, re.Match], dict[str, str | None]]
    required: tuple[str, ...] = ()


def _rule(name, pattern, extract=lambda raw, folded, m: {}, required=()):
    return Rule(name, re.compile(pattern), extract, tuple(required))


def _expression(raw, folded, match) -> dict:
    label = slots.tail_after(raw, folded, match.start("expr"))
    return {"expression": to_expression(match.group("expr")), "label": SENTENCE_END.sub("", label).strip()}


def to_expression(text: str) -> str | None:
    text = SENTENCE_END.sub("", fold(text))
    text = re.sub(
        rf"({NUMBER})\s*%\s*(?:de|of)\s*({NUMBER})", r"(\1/100*\2)", text
    )
    for pattern, symbol in WORD_OPERATORS:
        text = re.sub(pattern, symbol, text)
    text = text.replace("^", "**").replace("x", "*")
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    text = " ".join(text.split())
    if EXPRESSION_CHARS.match(text) and re.search(r"\d", text):
        return text
    return None


def _name(raw, folded, m, drop_target=False):
    tail = slots.tail_after(raw, folded, m.end())
    return slots.file_reference(raw, tail, drop_target)


def _file(raw, folded, m):
    return {"name": _name(raw, folded, m)}


def _code_file(raw, folded, m):
    return {"name": slots.quoted(raw) or slots.filename(raw)}


def _convert(raw, folded, m):
    return {"name": _name(raw, folded, m, drop_target=True), "target": slots.target_format(raw)}


def _tail(group: str, key: str):
    def extract(raw, folded, m):
        text = slots.tail_after(raw, folded, m.start(group))
        return {key: SENTENCE_END.sub("", text).strip() or None}

    return extract


RULES = (
    _rule("resume", r"\b(?:retom\w+|continu\w+|resume)\b.*\b(?:tarefas?|tasks?)\b"),
    _rule("remember", r"^(?:lembr\w+|memoriz\w+|aprend\w+|anot\w+|remember)\s+(?:que\s+|that\s+)?(?P<text>.+)$",
          _tail("text", "text"), ("text",)),
    _rule("recall", r"(?:o que (?:voce|vc) sabe sobre|o que eu te (?:disse|falei|ensinei) sobre|what do you know about)\s+(?P<query>.+)$",
          _tail("query", "query"), ("query",)),
    _rule("search_own_code", r"\b(?:procure|busque|pesquise|encontre)\b.*\b(?:no (?:meu )?codigo(?: do jarvis)?|no projeto|na base de codigo)\s+(?:por\s+)?(?P<query>.+)$",
          _tail("query", "query"), ("query",)),
    _rule("read_own_code", r"\b(?:leia|le|mostre|exiba)\b.*\b(?:arquivo|modulo|codigo)\b.*\b(?:do projeto|do jarvis|no projeto|no codigo)\b",
          _code_file, ("name",)),
    _rule("convert", r"\b(?:convert\w*|transform\w*|export\w*)\b",
          _convert, ("name", "target")),
    _rule("present", r"\b(?:apresent(?:e|ar|a)|rod\w+ (?:a )?apresentacao|inici\w+ (?:a |os )?(?:apresentacao|slides?)|present|start (?:the )?slideshow|run (?:the )?(?:presentation|slides))\b",
          _file, ("name",)),
    _rule("find_file", r"\b(?:ach\w+|encontr\w+|procur\w+|busc\w+|find|locate|search for)\b.*\b(?:arquivo|arquivos|documento|file|document)\b",
          _file, ("name",)),
    _rule("list_files", r"\b(?:list\w*|mostr\w*|ver|show)\b.*\b(?:arquivos|files|pasta|diretorio|folder)\b",
          lambda raw, folded, m: {"path": slots.quoted(raw)}),
    _rule("open_file", r"\b(?:abr\w+|open)\b", _file, ("name",)),
    _rule("time_now", r"\b(?:que horas|horas sao|hora atual|que dia e hoje|data de hoje|what time|what(?:'s| is) (?:the )?date|today'?s date)\b"),
    _rule("calculate", r"^(?:quanto (?:e|da|eh)|calcul\w*|what(?:'s| is)|how much is|compute)\s+(?P<expr>.+)$",
          _expression, ("expression",)),
)


def parse(text: str) -> Intent:
    raw = text.strip()
    folded = fold(raw)
    if EXPRESSION_CHARS.match(folded) and (expr := to_expression(raw)):
        return Intent("calculate", raw, {"expression": expr, "label": SENTENCE_END.sub("", raw).strip()})
    for rule in RULES:
        match = rule.pattern.search(folded)
        if not match:
            continue
        found = {k: v for k, v in rule.extract(raw, folded, match).items() if v}
        missing = tuple(k for k in rule.required if k not in found)
        if rule.name == "calculate" and missing:
            continue
        return Intent(rule.name, raw, found, missing)
    return Intent("unknown", raw)
