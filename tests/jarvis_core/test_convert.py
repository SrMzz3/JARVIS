import shutil
import struct
import subprocess
import wave
import zlib

import pytest

from openjarvis.jarvis_core.permissions import Risk
from openjarvis.jarvis_core.tools import Runner
from openjarvis.jarvis_core.tools.convert import Convert, backend_for, unique_path

from .helpers import FakeRunner, produce


def tiny_png():
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    row = b"\x00" + b"\xff\x00\x00" * 4
    header = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(row * 4)) + chunk(b"IEND", b""))


def source(workspace, name, content="conteúdo"):
    path = workspace / name
    path.write_text(content)
    return path


@pytest.mark.parametrize("src, target, backend", [
    ("docx", "pdf", "office"), ("odp", "pdf", "office"), ("xlsx", "csv", "office"),
    ("wav", "mp3", "ffmpeg"), ("mp4", "mp3", "ffmpeg"),
    ("png", "jpg", "imagemagick"), ("pdf", "txt", "pdftotext"),
    ("pdf", "docx", None), ("mp3", "png", None), ("pdf", "pdf", None), ("exe", "pdf", None),
])
def test_backend_selection(src, target, backend):
    assert backend_for(src, target) == backend


def test_unique_path_never_overwrites(workspace):
    source(workspace, "a.pdf")
    source(workspace, "a (1).pdf")
    assert unique_path(workspace, "a", "pdf") == workspace / "a (2).pdf"


def test_document_conversion_command_and_result(workspace):
    runner = FakeRunner(on_run=produce)
    path = source(workspace, "aula.pptx")
    result = Convert(runner).run({"path": str(path), "target": "pdf"})
    command = runner.ran[0]
    assert result.ok and result.data["path"] == str(workspace / "aula.pdf")
    assert command[0] == "/usr/bin/soffice" and "--headless" in command
    assert command[command.index("--convert-to") + 1] == "pdf"
    assert command[-1] == str(path)


def test_audio_conversion_drops_video_and_never_overwrites(workspace):
    runner = FakeRunner(on_run=produce)
    path = source(workspace, "clipe.mp4")
    result = Convert(runner).run({"path": str(path), "target": "mp3"})
    assert result.ok
    command = runner.ran[0]
    assert "-vn" in command and "-n" in command and command[command.index("-i") + 1] == str(path)


def test_existing_output_is_kept_and_new_name_is_used(workspace):
    runner = FakeRunner(on_run=produce)
    path = source(workspace, "nota.txt")
    original = source(workspace, "nota.pdf", "original")
    result = Convert(runner).run({"path": str(path), "target": "pdf"})
    assert result.data["path"] == str(workspace / "nota (1).pdf")
    assert original.read_text() == "original"


@pytest.mark.parametrize("name, target, program", [
    ("a.png", "jpg", "convert"), ("a.pdf", "txt", "pdftotext"), ("a.wav", "mp3", "ffmpeg"),
])
def test_other_backends_build_their_commands(workspace, name, target, program):
    runner = FakeRunner(on_run=produce)
    assert Convert(runner).run({"path": str(source(workspace, name)), "target": target}).ok
    assert runner.ran[0][0] == f"/usr/bin/{program}"


def test_imagemagick_prefers_magick_when_available(workspace):
    runner = FakeRunner(programs=("magick", "convert"), on_run=produce)
    Convert(runner).run({"path": str(source(workspace, "a.png")), "target": "jpg"})
    assert runner.ran[0][0] == "/usr/bin/magick"


def test_unsupported_pairs_and_missing_files_fail_cleanly(workspace):
    runner = FakeRunner()
    tool = Convert(runner)
    assert "Não sei converter" in tool.run({"path": str(source(workspace, "a.pdf")), "target": "docx"}).message
    assert "não existe" in tool.run({"path": str(workspace / "x.docx"), "target": "pdf"}).message
    assert runner.ran == []


def test_missing_program_explains_how_to_install(workspace):
    result = Convert(FakeRunner(programs=())).run({"path": str(source(workspace, "a.docx")), "target": "pdf"})
    assert not result.ok and "sudo apt install libreoffice" in result.message


def test_failures_are_retryable_and_leave_no_partial_file(workspace):
    path = source(workspace, "a.docx")
    failing = Convert(FakeRunner(on_run=lambda argv: (1, "erro do conversor")))
    result = failing.run({"path": str(path), "target": "pdf"})
    assert not result.ok and result.retryable and "erro do conversor" in result.message
    assert sorted(p.name for p in workspace.iterdir()) == ["a.docx"]

    def timeout(argv):
        raise subprocess.TimeoutExpired(argv, 1)

    assert Convert(FakeRunner(on_run=timeout)).run({"path": str(path), "target": "pdf"}).retryable


def test_a_zero_exit_without_output_is_a_failure(workspace):
    result = Convert(FakeRunner(on_run=lambda argv: (0, ""))).run(
        {"path": str(source(workspace, "a.docx")), "target": "pdf"})
    assert not result.ok


def test_action_declares_a_write_of_source_and_output(workspace):
    action = Convert(FakeRunner()).action({"path": str(workspace / "a.docx"), "target": ".PDF"})
    assert action.risk is Risk.WRITE
    assert action.paths == (workspace / "a.docx", workspace / "a.pdf")


needs = lambda *programs: pytest.mark.skipif(
    not all(shutil.which(p) for p in programs), reason=f"requer {programs}")


@needs("soffice", "pdftotext")
def test_real_text_to_pdf_and_back(workspace):
    path = source(workspace, "nota.txt", "Olá mundo da conversão")
    first = Convert(Runner()).run({"path": str(path), "target": "pdf"})
    assert first.ok, first.message
    pdf = workspace / "nota.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")
    second = Convert(Runner()).run({"path": str(pdf), "target": "txt"})
    assert second.ok, second.message
    assert "mundo" in (workspace / "nota (1).txt").read_text()
    assert path.read_text() == "Olá mundo da conversão"


@needs("convert")
def test_real_image_conversion(workspace):
    (workspace / "cor.png").write_bytes(tiny_png())
    result = Convert(Runner()).run({"path": str(workspace / "cor.png"), "target": "jpg"})
    assert result.ok, result.message
    assert (workspace / "cor.jpg").read_bytes().startswith(b"\xff\xd8")


@needs("ffmpeg")
def test_real_audio_conversion(workspace):
    with wave.open(str(workspace / "som.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\x00\x00" * 4000)
    result = Convert(Runner()).run({"path": str(workspace / "som.wav"), "target": "mp3"})
    assert result.ok, result.message
    assert (workspace / "som.mp3").stat().st_size > 0
