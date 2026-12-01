from pathlib import Path

from openjarvis.jarvis_core.tools.codebase import PROJECT_ROOT, ReadOwnCode, SearchOwnCode


def test_project_root_is_repository_root():
    assert (PROJECT_ROOT / "src" / "openjarvis").is_dir()


def test_search_own_code_finds_source_and_returns_line_numbers():
    result = SearchOwnCode().run({"query": "def build_jarvis"})
    assert result.ok
    assert any("assemble.py:" in item for item in result.data["matches"])


def test_search_own_code_rejects_too_short_queries():
    result = SearchOwnCode().run({"query": "x"})
    assert not result.ok


def test_read_own_code_reads_project_file():
    result = ReadOwnCode().run({"path": "src/openjarvis/jarvis_core/assemble.py"})
    assert result.ok
    assert "def build_jarvis" in result.message


def test_read_own_code_resolves_unique_basename():
    result = ReadOwnCode().run({"path": "assemble.py"})
    assert result.ok
    assert "src/openjarvis/jarvis_core/assemble.py" in result.message


def test_read_own_code_blocks_path_traversal_and_secrets():
    assert not ReadOwnCode().run({"path": "../../.ssh/id_rsa"}).ok
    assert not ReadOwnCode().run({"path": ".env"}).ok
    assert not ReadOwnCode().run({"path": "deploy/pythonanywhere/.jarvis.env.example"}).ok


def test_read_own_code_only_reads_source_extensions():
    result = ReadOwnCode().run({"path": "web/assets/models/vosk-model-small-pt-0.3.tar.gz"})
    assert not result.ok
