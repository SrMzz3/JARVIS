from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.reasoning.intent import fold
from openjarvis.jarvis_core.tools.base import ToolResult, require

# The tool can inspect only this checkout, never the user's home or arbitrary paths.
PROJECT_ROOT = Path(__file__).resolve().parents[4]
SOURCE_SUFFIXES = {
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".scss", ".toml", ".md", ".yml", ".yaml", ".json", ".sh",
}
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", "target",
}
BLOCKED_NAMES = {
    ".env", ".jarvis.env", "providers.toml", "credentials.json",
    "secrets.json", "id_rsa", "id_ed25519",
}
MAX_FILE_BYTES = 512_000


def _sensitive_name(name: str) -> bool:
    lowered = name.casefold()
    return (
        lowered in BLOCKED_NAMES
        or any(part in lowered for part in ("secret", "credential", "api_key", "apikey", "access_token"))
        or lowered.startswith(("id_rsa", "id_ed25519"))
    )
MAX_SEARCH_FILES = 4_000
MAX_RESULTS = 20
MAX_READ_LINES = 500


def _inside_project(value: str) -> Path | None:
    candidate = (PROJECT_ROOT / value).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError:
        return None
    relative_parts = candidate.relative_to(PROJECT_ROOT).parts
    if _sensitive_name(candidate.name) or any(part.lower() in SKIP_DIRS for part in relative_parts):
        return None
    return candidate


class SearchOwnCode:
    """Search source text inside the current JARVIS checkout (read-only)."""

    name = "search_own_code"

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "pesquisar no próprio código do JARVIS", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "query")
        query = str(args["query"]).strip()
        if len(query) < 2:
            return ToolResult(False, "A busca precisa ter pelo menos 2 caracteres.")
        needle = fold(query)
        results: list[str] = []
        scanned = 0
        for base, dirs, files in os.walk(PROJECT_ROOT):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            for filename in sorted(files):
                path = Path(base) / filename
                if path.suffix.lower() not in SOURCE_SUFFIXES or _sensitive_name(filename):
                    continue
                try:
                    path.resolve().relative_to(PROJECT_ROOT)
                except ValueError:
                    continue
                scanned += 1
                if scanned > MAX_SEARCH_FILES:
                    break
                try:
                    if path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    continue
                for line_no, line in enumerate(lines, 1):
                    if needle in fold(line):
                        excerpt = line.strip()
                        if len(excerpt) > 180:
                            excerpt = excerpt[:177] + "..."
                        results.append(f"{path.relative_to(PROJECT_ROOT)}:{line_no}: {excerpt}")
                        if len(results) >= MAX_RESULTS:
                            break
                if len(results) >= MAX_RESULTS or scanned > MAX_SEARCH_FILES:
                    break
            if len(results) >= MAX_RESULTS or scanned > MAX_SEARCH_FILES:
                break
        if not results:
            return ToolResult(True, f"Não encontrei “{query}” nos arquivos de código do projeto ({scanned} arquivos verificados).",
                              {"matches": [], "files_scanned": scanned})
        message = f"Encontrei {len(results)} ocorrência(s) para “{query}”:\n" + "\n".join(results)
        if len(results) == MAX_RESULTS:
            message += "\nResultado limitado às primeiras 20 ocorrências."
        return ToolResult(True, message, {"matches": results, "files_scanned": scanned})


class ReadOwnCode:
    """Read a bounded source file from the current JARVIS checkout (read-only)."""

    name = "read_own_code"

    def action(self, args: dict[str, Any]) -> Action:
        return Action(Risk.READ, "ler um arquivo do próprio código do JARVIS", tool=self.name)

    def run(self, args: dict[str, Any]) -> ToolResult:
        require(args, "path")
        raw_path = str(args["path"]).strip()
        path = _inside_project(raw_path)
        if path is None:
            return ToolResult(False, "Acesso negado: só posso ler arquivos permitidos dentro do projeto JARVIS.")
        if not path.exists() and "/" not in raw_path and "\\" not in raw_path:
            candidates: list[Path] = []
            for base, dirs, files in os.walk(PROJECT_ROOT):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
                if raw_path.casefold() in {name.casefold() for name in files}:
                    candidate = Path(base) / next(name for name in files if name.casefold() == raw_path.casefold())
                    try:
                        candidate.resolve().relative_to(PROJECT_ROOT)
                    except ValueError:
                        continue
                    if candidate.suffix.lower() in SOURCE_SUFFIXES and not _sensitive_name(candidate.name):
                        candidates.append(candidate)
                if len(candidates) > 10:
                    break
            if len(candidates) == 1:
                path = candidates[0]
            elif len(candidates) > 1:
                options = "\n".join(str(item.relative_to(PROJECT_ROOT)) for item in candidates[:10])
                return ToolResult(False, f"Encontrei mais de um arquivo chamado {raw_path}. Informe o caminho completo:\n{options}")
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            return ToolResult(False, "Esse caminho não é um arquivo de código/documentação permitido.")
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                return ToolResult(False, "Arquivo muito grande para leitura direta.")
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            return ToolResult(False, f"Não consegui ler o arquivo: {type(exc).__name__}.")
        selected = lines[:MAX_READ_LINES]
        content = "\n".join(f"{i}: {line}" for i, line in enumerate(selected, 1))
        if len(lines) > MAX_READ_LINES:
            content += f"\n... leitura limitada às primeiras {MAX_READ_LINES} linhas."
        return ToolResult(True, f"Arquivo: {path.relative_to(PROJECT_ROOT)} ({len(lines)} linhas)\n{content}",
                          {"path": str(path.relative_to(PROJECT_ROOT)), "total_lines": len(lines)})


__all__ = ["PROJECT_ROOT", "ReadOwnCode", "SearchOwnCode"]
