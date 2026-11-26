from __future__ import annotations

from pathlib import Path
from typing import Any

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.tools.base import Runner, ToolResult, require

OPENABLE = {
    "pdf", "odt", "ods", "odp", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt",
    "md", "csv", "rtf", "html", "png", "jpg", "jpeg", "gif", "webp", "bmp", "svg",
    "mp3", "wav", "ogg", "flac", "mp4", "mkv", "webm", "avi", "mov",
}
SLIDES = {"odp", "ppt", "pptx", "pps", "ppsx"}
OFFICE_BINARIES = ("soffice", "libreoffice")


def extension(path: Path) -> str:
    return path.suffix.lstrip(".").casefold()


class OpenFile:
    name = "open_file"

    def __init__(self, runner: Runner):
        self._runner = runner

    def action(self, args: dict[str, Any]) -> Action:
        require(args, "path")
        return Action(Risk.READ, "abrir um arquivo", tool=self.name, paths=(Path(args["path"]),))

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = Path(args["path"])
        if extension(path) not in OPENABLE:
            return ToolResult(False, f"Só abro documentos, imagens, áudio e vídeo, não “{path.name}”.")
        if not path.is_file():
            return ToolResult(False, f"O arquivo {path} não existe.")
        opener = self._runner.which("xdg-open")
        if not opener:
            return ToolResult(False, "O xdg-open não está instalado.")
        self._runner.spawn([opener, str(path)])
        return ToolResult(True, f"Abrindo {path.name}.", {"path": str(path)})


class Present:
    name = "present"

    def __init__(self, runner: Runner):
        self._runner = runner

    def action(self, args: dict[str, Any]) -> Action:
        require(args, "path")
        return Action(Risk.READ, "apresentar slides", tool=self.name, paths=(Path(args["path"]),))

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = Path(args["path"])
        if extension(path) not in SLIDES:
            return ToolResult(False, f"“{path.name}” não é uma apresentação (odp, ppt ou pptx).")
        if not path.is_file():
            return ToolResult(False, f"O arquivo {path} não existe.")
        office = next(filter(None, (self._runner.which(b) for b in OFFICE_BINARIES)), None)
        if not office:
            return ToolResult(False, "O LibreOffice Impress não está instalado.")
        self._runner.spawn([office, "--show", str(path)])
        return ToolResult(True, f"Iniciando a apresentação {path.name}.", {"path": str(path)})
