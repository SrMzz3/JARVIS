from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from openjarvis.jarvis_core.permissions import Action, Risk
from openjarvis.jarvis_core.tools.base import Runner, ToolResult, require
from openjarvis.jarvis_core.tools.launch import extension

DOC_INPUTS = {"odt", "ods", "odp", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "rtf", "txt", "html", "csv"}
DOC_TARGETS = {"pdf", "docx", "odt", "txt", "html", "xlsx", "ods", "csv", "pptx", "odp"}
AUDIO = {"mp3", "wav", "ogg", "flac", "m4a", "aac"}
MEDIA = AUDIO | {"mp4", "mkv", "webm", "avi", "mov"}
IMAGES = {"png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff"}
OFFICE_FILTERS = {"txt": "txt:Text", "csv": "csv:Text - txt - csv (StarCalc)"}
INSTALL_HINTS = {
    "office": "sudo apt install libreoffice",
    "ffmpeg": "sudo apt install ffmpeg",
    "imagemagick": "sudo apt install imagemagick",
    "pdftotext": "sudo apt install poppler-utils",
}


class Convert:
    name = "convert"

    def __init__(self, runner: Runner, timeout: float = 180):
        self._runner = runner
        self._timeout = timeout

    def action(self, args: dict[str, Any]) -> Action:
        require(args, "path", "target")
        source = Path(args["path"])
        return Action(Risk.WRITE, "converter um arquivo", tool=self.name,
                      paths=(source, source.with_suffix("." + _target(args))))

    def run(self, args: dict[str, Any]) -> ToolResult:
        source, target = Path(args["path"]), _target(args)
        backend = backend_for(extension(source), target)
        if not source.is_file():
            return ToolResult(False, f"O arquivo {source} não existe.")
        if backend is None:
            return ToolResult(False, f"Não sei converter .{extension(source)} para .{target}.")
        with tempfile.TemporaryDirectory(prefix="jarvis-convert-") as scratch:
            produced = Path(scratch) / f"{source.stem}.{target}"
            command = self._command(backend, source, target, Path(scratch), produced)
            if isinstance(command, ToolResult):
                return command
            failure = self._execute(command, produced)
            if failure:
                return failure
            final = unique_path(source.parent, source.stem, target)
            shutil.move(str(produced), final)
        return ToolResult(True, f"Convertido: {final.name}", {"path": str(final)})

    def _execute(self, command: list[str], produced: Path) -> ToolResult | None:
        try:
            code, detail = self._runner.run(command, self._timeout)
        except subprocess.TimeoutExpired:
            return ToolResult(False, "A conversão demorou demais.", retryable=True)
        except OSError as err:
            return ToolResult(False, f"Não consegui iniciar o conversor: {err}")
        if code != 0 or not produced.exists():
            return ToolResult(False, f"A conversão falhou: {detail[:200] or 'sem detalhes'}", retryable=True)
        return None

    def _command(self, backend: str, source: Path, target: str, scratch: Path, produced: Path):
        if backend == "office":
            program = next(filter(None, (self._runner.which(b) for b in ("soffice", "libreoffice"))), None)
            if not program:
                return _missing(backend)
            profile = Path(tempfile.gettempdir()) / "jarvis-lo-profile"
            return [program, f"-env:UserInstallation={profile.as_uri()}", "--headless",
                    "--convert-to", OFFICE_FILTERS.get(target, target),
                    "--outdir", str(scratch), str(source)]
        if backend == "ffmpeg":
            program = self._runner.which("ffmpeg")
            if not program:
                return _missing(backend)
            drop_video = ["-vn"] if target in AUDIO else []
            return [program, "-nostdin", "-loglevel", "error", "-n", "-i", str(source), *drop_video, str(produced)]
        if backend == "imagemagick":
            program = next(filter(None, (self._runner.which(b) for b in ("magick", "convert"))), None)
            if not program:
                return _missing(backend)
            return [program, str(source), str(produced)]
        program = self._runner.which("pdftotext")
        if not program:
            return _missing("pdftotext")
        return [program, "-layout", str(source), str(produced)]


def backend_for(source_ext: str, target: str) -> str | None:
    if source_ext == target:
        return None
    if source_ext == "pdf" and target == "txt":
        return "pdftotext"
    if source_ext in DOC_INPUTS and target in DOC_TARGETS:
        return "office"
    if source_ext in MEDIA and target in MEDIA:
        return "ffmpeg"
    if source_ext in IMAGES and target in IMAGES:
        return "imagemagick"
    return None


def unique_path(folder: Path, stem: str, ext: str) -> Path:
    candidate = folder / f"{stem}.{ext}"
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stem} ({counter}).{ext}"
        counter += 1
    return candidate


def _target(args: dict[str, Any]) -> str:
    return str(args["target"]).lstrip(".").casefold()


def _missing(backend: str) -> ToolResult:
    return ToolResult(False, f"Falta um programa para essa conversão. Instale com: {INSTALL_HINTS[backend]}")
