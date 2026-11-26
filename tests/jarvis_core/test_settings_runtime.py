import pytest

from openjarvis.jarvis_core import load_settings, open_runtime
from openjarvis.jarvis_core.permissions import Action, Risk


def test_defaults_to_a_private_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = load_settings(tmp_path / "jc")
    assert settings.autonomy == "strict"
    assert settings.allowed_dirs == ((tmp_path / "Jarvis").resolve(),)


def test_reads_settings_file(tmp_path):
    home = tmp_path / "jc"
    home.mkdir()
    docs = tmp_path / "docs"
    (home / "settings.toml").write_text(
        f'[permissions]\nautonomy = "balanced"\nallowed_dirs = ["{docs}"]\n'
    )
    settings = load_settings(home)
    assert settings.autonomy == "balanced"
    assert settings.allowed_dirs == (docs.resolve(),)


def test_invalid_autonomy_fails_loudly(tmp_path):
    home = tmp_path / "jc"
    home.mkdir()
    (home / "settings.toml").write_text('[permissions]\nautonomy = "total"\n')
    with pytest.raises(ValueError):
        load_settings(home)


def test_runtime_wires_everything_and_denies_by_default(tmp_path):
    runtime = open_runtime(load_settings(tmp_path / "jc"))
    fact = runtime.knowledge.teach("gosto de café sem açúcar", kind="preference")
    task = runtime.tasks.create("meta", [])
    assert runtime.knowledge.search("café")[0].id == fact.id
    assert runtime.tasks.get(task.id) is not None
    assert not runtime.gate.check(Action(Risk.SYSTEM, "reiniciar")).allowed
    assert runtime.audit.recent()[0].allowed is False
    runtime.close()


def test_runtime_protects_its_own_data_directory(tmp_path):
    home = tmp_path / "jc"
    runtime = open_runtime(load_settings(home))
    own_db = Action(Risk.READ, "ler banco", paths=(home / "jarvis.db",))
    assert not runtime.gate.check(own_db).allowed
    runtime.close()


def test_consult_settings_are_off_by_default_and_validated(tmp_path):
    home = tmp_path / "jc"
    home.mkdir()
    assert load_settings(home).consult_enabled is False
    assert load_settings(home).cross_check == 1
    (home / "settings.toml").write_text("[consult]\nenabled = true\ncross_check = 2\n")
    settings = load_settings(home)
    assert settings.consult_enabled is True and settings.cross_check == 2
    (home / "settings.toml").write_text("[consult]\ncross_check = 9\n")
    with pytest.raises(ValueError):
        load_settings(home)


def test_providers_command_line_report(tmp_path, monkeypatch, capsys):
    from openjarvis.jarvis_core.__main__ import main

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jc"))
    assert main(["--providers"]) == 0
    out = capsys.readouterr().out
    assert "Nenhum provedor configurado" in out and "desativadas" in out
