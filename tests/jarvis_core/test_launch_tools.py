from .helpers import FakeRunner

from openjarvis.jarvis_core.permissions import Risk
from openjarvis.jarvis_core.tools.launch import OpenFile, Present


def make(workspace, name):
    path = workspace / name
    path.write_text("x")
    return path


def test_open_file_spawns_xdg_open_without_a_shell(workspace):
    runner, path = FakeRunner(), make(workspace, "nota.pdf")
    result = OpenFile(runner).run({"path": str(path)})
    assert result.ok
    assert runner.spawned == [["/usr/bin/xdg-open", str(path)]]


def test_open_file_refuses_executables_and_unknown_types(workspace):
    runner = FakeRunner()
    for name in ("script.sh", "programa.desktop", "binario.exe", "semextensao"):
        assert not OpenFile(runner).run({"path": str(make(workspace, name))}).ok
    assert runner.spawned == []


def test_open_file_reports_missing_file_and_missing_opener(workspace):
    assert not OpenFile(FakeRunner()).run({"path": str(workspace / "nada.pdf")}).ok
    path = make(workspace, "a.pdf")
    result = OpenFile(FakeRunner(programs=())).run({"path": str(path)})
    assert not result.ok and "xdg-open" in result.message


def test_open_file_declares_a_read_of_the_file(workspace):
    action = OpenFile(FakeRunner()).action({"path": str(workspace / "a.pdf")})
    assert action.risk is Risk.READ and action.paths == (workspace / "a.pdf",)


def test_present_launches_impress_in_show_mode(workspace):
    runner, path = FakeRunner(), make(workspace, "aula.odp")
    assert Present(runner).run({"path": str(path)}).ok
    assert runner.spawned == [["/usr/bin/soffice", "--show", str(path)]]


def test_present_falls_back_to_libreoffice_binary(workspace):
    runner, path = FakeRunner(programs=("libreoffice",)), make(workspace, "aula.pptx")
    assert Present(runner).run({"path": str(path)}).ok
    assert runner.spawned[0][0] == "/usr/bin/libreoffice"


def test_present_rejects_non_presentations_and_missing_office(workspace):
    assert not Present(FakeRunner()).run({"path": str(make(workspace, "nota.pdf"))}).ok
    result = Present(FakeRunner(programs=())).run({"path": str(make(workspace, "a.odp"))})
    assert not result.ok and "Impress" in result.message
