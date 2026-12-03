from fastapi.testclient import TestClient


def test_mobile_integrations_report_configured_services(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-eleven-key")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    with TestClient(app) as client:
        created = client.post("/auth/register", json={"username": "mobiletest", "password": "password-123"})
        assert created.status_code == 200
        result = client.get("/api/core/integrations")
        assert result.status_code == 200
        data = result.json()
        assert data["consult_enabled"] is True
        assert data["providers"] == ["gemini", "groq"]
        assert data["voice"]["available"] is True
        assert data["voice"]["voice"] == "JBFqnCBsd6RMkjVDRZzb"


def test_speech_endpoint_explains_missing_elevenlabs_key(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with TestClient(app) as client:
        created = client.post("/auth/register", json={"username": "speechtest", "password": "password-123"})
        assert created.status_code == 200
        result = client.post("/api/core/speech", json={"text": "Olá"})
        assert result.status_code == 503
        assert "ElevenLabs" in result.json()["detail"]
