from pathlib import Path

from openjarvis.jarvis_core.permissions import Risk
from openjarvis.jarvis_core.tools.files import FindFile, ListFiles, resolve_reference


def touch(root: Path, *names: str):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")


def test_list_files_hides_dotfiles_and_marks_folders(workspace):
    touch(workspace, "b.txt", "A.txt", ".segredo", "pasta/c.txt")
    result = ListFiles([workspace]).run({})
    assert result.ok
    assert result.data["entries"] == ["A.txt", "b.txt", "pasta/"]


def test_list_files_truncates_long_listings(workspace):
    touch(workspace, *[f"f{i:03}.txt" for i in range(60)])
    result = ListFiles([workspace]).run({})
    assert len(result.data["entries"]) == 50
    assert "e mais 10" in result.message


def test_list_files_declares_a_read_of_its_target(workspace):
    action = ListFiles([workspace]).action({})
    assert action.risk is Risk.READ and action.paths == (workspace,)


def test_find_prefers_the_exact_name(workspace):
    touch(workspace, "relatorio.odt", "relatorio final.odt")
    result = FindFile([workspace]).run({"name": "relatorio.odt"})
    assert result.ok and result.data["path"].endswith("/relatorio.odt")


def test_find_is_accent_and_case_insensitive(workspace):
    touch(workspace, "Relatório de Redes.odt")
    result = FindFile([workspace]).run({"name": "relatorio redes"})
    assert result.ok and result.data["path"].endswith("Relatório de Redes.odt")


def test_find_reports_ambiguity_instead_of_guessing(workspace):
    touch(workspace, "aula 1 redes.odp", "aula 2 redes.odp")
    result = FindFile([workspace]).run({"name": "redes"})
    assert not result.ok
    assert len(result.data["candidates"]) == 2


def test_find_ignores_hidden_files_and_protected_names(workspace):
    touch(workspace, ".env", ".oculta/redes.odt", "pasta/.env")
    result = FindFile([workspace]).run({"name": "env"})
    assert not result.ok
    assert not FindFile([workspace]).run({"name": "redes"}).ok


def test_find_reports_when_nothing_matches(workspace):
    result = FindFile([workspace]).run({"name": "inexistente"})
    assert not result.ok and "Não encontrei" in result.message


def test_find_accepts_explicit_paths_inside_the_roots(workspace):
    touch(workspace, "pasta/a.txt")
    result = FindFile([workspace]).run({"name": "pasta/a.txt"})
    assert result.ok and result.data["path"] == str(workspace / "pasta" / "a.txt")


def test_find_declares_a_read_of_every_root(workspace, tmp_path):
    other = tmp_path / "outra"
    assert FindFile([workspace, other]).action({"name": "x"}).paths == (workspace, other)


def test_resolve_reference_handles_missing_and_absolute(workspace):
    touch(workspace, "a.txt")
    assert resolve_reference("a.txt", [workspace]) == workspace / "a.txt"
    assert resolve_reference("nada.txt", [workspace]) is None
    assert resolve_reference(str(workspace / "a.txt"), []) == workspace / "a.txt"
