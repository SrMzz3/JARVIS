"""Render Blueprint matches the JARVIS Core web application."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = ROOT / "render.yaml"
DOC = ROOT / "docs/deployment/render.md"


def _service() -> dict:
    data = yaml.safe_load(BLUEPRINT.read_text(encoding="utf-8"))
    assert set(data) == {"services"}
    assert len(data["services"]) == 1
    return data["services"][0]


def _env(service: dict) -> dict[str, dict]:
    return {item["key"]: item for item in service["envVars"]}


def test_render_starts_the_jarvis_web_application() -> None:
    service = _service()
    assert service["runtime"] == "python"
    assert service["buildCommand"] == "pip install -r requirements.txt"
    assert service["startCommand"] == (
        "uvicorn openjarvis.jarvis_core.web:app --app-dir src "
        "--host 0.0.0.0 --port $PORT"
    )
    assert service["healthCheckPath"] == "/health"
    assert service["plan"] == "free"


def test_render_generates_basic_auth_password() -> None:
    env = _env(_service())
    assert env["JARVIS_DEPLOYMENT"] == {"key": "JARVIS_DEPLOYMENT", "value": "online"}
    assert env["JARVIS_WEB_USERNAME"] == {"key": "JARVIS_WEB_USERNAME", "value": "jarvis"}
    assert env["JARVIS_WEB_PASSWORD"] == {
        "key": "JARVIS_WEB_PASSWORD",
        "generateValue": True,
    }


def test_render_uses_ephemeral_runtime_home_and_documents_limits() -> None:
    env = _env(_service())
    assert env["JARVIS_HOME"] == {"key": "JARVIS_HOME", "value": "/tmp/jarvis"}
    docs = DOC.read_text(encoding="utf-8").lower()
    assert "ephemeral" in docs
    assert "providers.toml" in docs
    assert "browser session" in docs and "httponly" in docs
