from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Sequence

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.permissions.policy import PROTECTED_NAMES
from openjarvis.jarvis_core.reasoning.intent import fold
from openjarvis.jarvis_core.tools.base import ToolResult, require

MAX_SCANNED = 20000
MAX_LISTED = 50
MAX_CANDIDATES = 5


def resolve_reference(name: str, roots: Sequence[Path]) -> Path | None:
    candidate = Path(name).expanduser()
    if candidate.is_absolute():
        return candidate if candidate.exists() else None
    for root in roots:
        if (root / candidate).exists():
            return root / candidate
    return None


class ListFiles:
    name = "list_files"

    def __init__(self, roots: Sequence[Path]):
        self._roots = tuple(roots)

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "listar arquivos", tool=self.name, paths=(self._target(args),))

    def run(self, args: dict[str, Any]) -> ToolResult:
        target = self._target(args)
        if not target.is_dir():
            return ToolResult(False, f"{target} não é uma pasta.")
        entries = sorted(
            (p.name + ("/" if p.is_dir() else "")
             for p in target.iterdir() if not p.name.startswith(".")),
            key=str.casefold,
        )
        shown = entries[:MAX_LISTED]
        extra = len(entries) - len(shown)
        text = f"{target} ({len(entries)} itens):\n" + "\n".join(shown) if shown else f"{target} está vazia."
        if extra > 0:
            text += f"\n... e mais {extra}."
        return ToolResult(True, text, {"entries": shown})

    def _target(self, args: dict[str, Any]) -> Path:
        if args.get("path"):
            return (resolve_reference(args["path"], self._roots) or Path(args["path"]).expanduser()).resolve()
        return self._roots[0].resolve()


class FindFile:
    name = "find_file"

    def __init__(self, roots: Sequence[Path]):
        self._roots = tuple(roots)

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "procurar um arquivo", tool=self.name, paths=self._roots)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "name")
        query = args["name"]
        direct = resolve_reference(query, self._roots) if _looks_like_path(query) else None
        if direct is not None:
            return ToolResult(True, f"Encontrei {direct}.", {"path": str(direct)})
        scored = self._scan(fold(query))
        if not scored:
            return ToolResult(False, f"Não encontrei nenhum arquivo parecido com “{query}”.")
        best = max(score for score, _ in scored)
        top = sorted(p for score, p in scored if score == best)
        if len(top) > 1:
            listed = "\n".join(str(p) for p in top[:MAX_CANDIDATES])
            return ToolResult(False, f"Achei mais de um candidato para “{query}”, diga qual:\n{listed}",
                              {"candidates": [str(p) for p in top[:MAX_CANDIDATES]]})
        return ToolResult(True, f"Encontrei {top[0]}.", {"path": str(top[0])})

    def _scan(self, folded_query: str) -> list[tuple[int, Path]]:
        tokens = folded_query.split()
        found, seen = [], 0
        for root in self._roots:
            for base, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for filename in files:
                    seen += 1
                    if seen > MAX_SCANNED:
                        return found
                    if filename.startswith(".") or filename in PROTECTED_NAMES:
                        continue
                    score = _score(fold(filename), folded_query, tokens)
                    if score:
                        found.append((score, Path(base) / filename))
        return found


def _looks_like_path(text: str) -> bool:
    return "/" in text or text.startswith("~")


def _score(folded_name: str, query: str, tokens: list[str]) -> int:
    stem = folded_name.rsplit(".", 1)[0]
    if folded_name == query:
        return 3
    if stem == query:
        return 2
    return 1 if tokens and all(t in folded_name for t in tokens) else 0
