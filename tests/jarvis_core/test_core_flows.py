import shutil

import pytest

from openjarvis.jarvis_core.core import Jarvis

from .helpers import Approver, FakeRunner, produce


def jarvis(runtime, runner=None):
    from openjarvis.jarvis_core.tools import build_tools

    return Jarvis(runtime, build_tools(runtime, runner or FakeRunner(on_run=produce)))


def test_simple_tasks_are_solved_without_any_network(make_runtime, no_network):
    j = jarvis(make_runtime())
    assert j.handle("quanto é 2+3*4?").text == "2+3*4 = 14"
    assert j.handle("calcule 15% de 200").text == "15% de 200 = 30"
    assert j.handle("lembre que meu professor de redes é o Carlos").kind == "done"
    assert "Carlos" in j.handle("o que você sabe sobre professor?").text
    assert j.handle("que horas são?").kind == "done"


def test_local_tools_work_without_any_network(make_runtime, workspace, no_network):
    (workspace / "relatório de redes.odt").write_text("x")
    runner = FakeRunner(on_run=produce)
    j = jarvis(make_runtime(), runner)
    assert j.handle("abra o relatório de redes").kind == "done"
    assert runner.spawned == [["/usr/bin/xdg-open", str(workspace / "relatório de redes.odt")]]
    assert j.handle("converta o relatório de redes para pdf").kind == "done"
    assert (workspace / "relatório de redes.pdf").exists()


@pytest.mark.skipif(not shutil.which("soffice"), reason="requer LibreOffice")
def test_real_conversion_from_a_spoken_request(make_runtime, workspace, no_network):
    (workspace / "nota.txt").write_text("Olá mundo")
    from openjarvis.jarvis_core.tools import Runner

    response = jarvis(make_runtime(), Runner()).handle("converta nota.txt para pdf")
    assert response.kind == "done", response.text
    assert (workspace / "nota.pdf").read_bytes().startswith(b"%PDF")


def test_slides_are_presented_through_impress(make_runtime, workspace):
    (workspace / "aula 1.odp").write_text("x")
    runner = FakeRunner()
    assert jarvis(make_runtime(), runner).handle("apresente aula 1").kind == "done"
    assert runner.spawned == [["/usr/bin/soffice", "--show", str(workspace / "aula 1.odp")]]


def test_unknown_requests_ask_for_help_and_create_no_task(make_runtime):
    rt = make_runtime()
    response = jarvis(rt).handle("escreva um poema sobre o mar")
    assert response.kind == "needs_assistance" and rt.tasks.list() == []


def test_missing_details_become_questions_and_create_no_task(make_runtime):
    rt = make_runtime()
    j = jarvis(rt)
    assert j.handle("converta").text == "Qual arquivo?"
    assert j.handle("converta aula.odp").text == "Para qual formato devo converter?"
    assert rt.tasks.list() == []


def test_ambiguous_files_are_not_guessed(make_runtime, workspace):
    for name in ("aula 1 redes.odp", "aula 2 redes.odp"):
        (workspace / name).write_text("x")
    runner = FakeRunner()
    response = jarvis(make_runtime(), runner).handle("apresente redes")
    assert response.kind == "failed" and "mais de um candidato" in response.text
    assert runner.spawned == []


def test_strict_mode_needs_approval_to_convert(make_runtime, workspace):
    (workspace / "a.docx").write_text("x")
    denied = jarvis(make_runtime("strict", Approver(False)))
    assert denied.handle("converta a.docx para pdf").kind == "failed"
    assert not (workspace / "a.pdf").exists()

    approver = Approver(True)
    allowed = jarvis(make_runtime("strict", approver))
    assert allowed.handle("converta a.docx para pdf").kind == "done"
    assert [a.tool for a in approver.asked] == ["convert"]


def test_files_outside_the_workspace_need_approval(make_runtime, tmp_path):
    outside = tmp_path / "fora.pdf"
    outside.write_text("x")
    runner = FakeRunner()
    refused = jarvis(make_runtime(approver=Approver(False)), runner)
    assert refused.handle(f"abra {outside}").kind == "failed" and runner.spawned == []
    granted = jarvis(make_runtime(approver=Approver(True)), runner)
    assert granted.handle(f"abra {outside}").kind == "done" and len(runner.spawned) == 1


def test_protected_locations_are_denied_even_if_the_user_would_approve(make_runtime, tmp_path):
    secret = tmp_path / ".ssh" / "chave.pdf"
    secret.parent.mkdir()
    secret.write_text("x")
    approver, runner = Approver(True), FakeRunner()
    response = jarvis(make_runtime(approver=approver), runner).handle(f"abra {secret}")
    assert response.kind == "failed" and approver.asked == [] and runner.spawned == []


def test_every_decision_is_audited_and_history_is_kept(make_runtime):
    rt = make_runtime()
    jarvis(rt).handle("quanto é 1+1")
    assert rt.audit.recent()[0].tool == "calculate"
    assert [e.role for e in rt.history.recent("default")] == ["user", "jarvis"]


def test_resume_intent_continues_interrupted_work(make_runtime, workspace):
    from openjarvis.jarvis_core.memory import StepSpec

    rt = make_runtime()
    task = rt.tasks.create("somar", [StepSpec("calcular", "calculate", {"expression": "1+1"})])
    rt.tasks.set_status(task.id, "running")
    response = jarvis(rt).handle("retome a tarefa")
    assert response.kind == "done" and "1+1 = 2" in response.text
    assert jarvis(rt).handle("retome a tarefa").text == "Não há tarefas para retomar."


def test_command_line_one_shot(tmp_path, monkeypatch, capsys):
    from openjarvis.jarvis_core.__main__ import main

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jc"))
    assert main(["-c", "quanto é 1+1"]) == 0
    assert capsys.readouterr().out.strip() == "1+1 = 2"
    assert (tmp_path / "Jarvis").is_dir()


def test_jarvis_recalls_previous_question_from_same_session(make_runtime):
    rt = make_runtime()
    j = jarvis(rt)
    j.handle("qual é a capital da França?", session="chat_abc")
    answer = j.handle("qual foi minha pergunta anterior?", session="chat_abc")
    assert "qual é a capital da França?" in answer.text
    assert "qual é a capital da França?" not in j.handle(
        "qual foi minha pergunta anterior?", session="outra_conversa"
    ).text


def test_jarvis_does_not_mix_context_between_conversations(make_runtime):
    rt = make_runtime()
    j = jarvis(rt)
    j.handle("minha primeira pergunta", session="one")
    j.handle("minha segunda pergunta", session="two")
    answer = j.handle("qual foi minha pergunta anterior?", session="one")
    assert "minha primeira pergunta" in answer.text
    assert "minha segunda pergunta" not in answer.text
