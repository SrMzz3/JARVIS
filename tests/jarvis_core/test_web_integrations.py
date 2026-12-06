from fastapi.testclient import TestClient


def test_mobile_integrations_report_configured_services(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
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


def test_mobile_sessions_endpoint_lists_recent_conversations(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    with TestClient(app) as client:
        assert client.post("/auth/register", json={"username":"sessiontest", "password":"password-123"}).status_code == 200
        from openjarvis.jarvis_core.web import _auth_connection
        import hashlib
        token = client.cookies.get("jarvis_session")
        with _auth_connection() as conn:
            user_id = conn.execute("SELECT user_id FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()["user_id"]
        client.get("/api/core/history")
        runtime = app.state.runtimes[user_id]
        runtime.history.append("main", "user", "Oi Jarvis")
        runtime.history.append("main", "assistant", "Olá!")
        runtime.history.append("chat_ab12", "user", "Abrir agenda")
        result = client.get("/api/core/sessions")
        assert result.status_code == 200
        sessions = result.json()["items"]
        assert {item["session"] for item in sessions} == {"main", "chat_ab12"}
        assert sessions[0]["messages"] == 1


def test_oauth_authorize_requires_server_credentials(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    with TestClient(app) as client:
        assert client.post("/auth/register", json={"username":"oauthtest", "password":"password-123"}).status_code == 200
        result = client.get("/api/core/oauth/google/authorize")
        assert result.status_code == 503
        assert "credenciais OAuth" in result.json()["detail"]


def test_account_preferences_are_shared_and_persist_per_account(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    with TestClient(app) as mobile_client:
        created = mobile_client.post("/auth/register", json={"username": "themeaccount", "password": "password-123"})
        assert created.status_code == 200
        assert mobile_client.get("/api/core/preferences").json() == {"theme": "orbital", "voice_engine": "browser"}
        updated = mobile_client.put("/api/core/preferences", json={"theme": "emerald", "voice_engine": "local"})
        assert updated.status_code == 200
        assert updated.json() == {"theme": "emerald", "voice_engine": "local"}
        token = mobile_client.cookies.get("jarvis_session")

    # A separate browser client can authenticate against the exact same account store.
    with TestClient(app) as web_client:
        logged_in = web_client.post("/auth/login", json={"username": "themeaccount", "password": "password-123"})
        assert logged_in.status_code == 200
        assert web_client.get("/api/core/preferences").json() == {"theme": "emerald", "voice_engine": "local"}
        assert web_client.put("/api/core/preferences", json={"theme": "not-a-theme"}).status_code == 400


def test_preferences_require_authentication(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    with TestClient(app) as client:
        assert client.get("/api/core/preferences").status_code == 401
        assert client.put("/api/core/preferences", json={"theme": "violet"}).status_code == 401


def test_chat_route_reaches_core_and_reports_loaded_provider_names(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    with TestClient(app) as client:
        assert client.post("/auth/register", json={"username": "corechat", "password": "password-123"}).status_code == 200
        status = client.get("/api/core/status")
        assert status.status_code == 200
        assert status.json()["providers"] == ["gemini"]
        reply = client.post("/api/core/chat", json={"message": "Quanto é 2 + 2?", "session": "main"})
        assert reply.status_code == 200
        assert reply.json()["text"]
        history = client.get("/api/core/history?session=main")
        assert history.status_code == 200
        assert [item["role"] for item in history.json()["items"]] == ["user", "jarvis"]


def test_auth_session_probe_confirms_cookie_roundtrip(tmp_path, monkeypatch):
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    with TestClient(app) as client:
        assert client.get("/auth/session").json() == {"authenticated": False, "cookie_present": False, "session_found": False, "backend": "local", "active_sessions": 0, "database_fingerprint": None}
        assert client.post("/auth/register", json={"username": "cookieprobe", "password": "password-123"}).status_code == 200
        assert client.get("/auth/session").json() == {"authenticated": True, "cookie_present": True, "session_found": True, "backend": "local", "active_sessions": 1, "database_fingerprint": None}
        client.post("/auth/logout")
        assert client.get("/auth/session").json() == {"authenticated": False, "cookie_present": False, "session_found": False, "backend": "local", "active_sessions": 0, "database_fingerprint": None}


def test_conversation_history_survives_runtime_recreation_and_relogin(tmp_path, monkeypatch):
    import threading
    from openjarvis.jarvis_core.web import app

    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "jarvis"))
    with TestClient(app) as client:
        assert client.post("/auth/register", json={"username": "historypersist", "password": "password-123"}).status_code == 200
        response = client.post("/api/core/chat", json={"message": "Guarde esta conversa", "session": "main"})
        assert response.status_code == 200
        user_id = app.state.jarvis_instances.keys().__iter__().__next__()
        app.state.runtimes[user_id].close()
        app.state.runtimes.pop(user_id)
        app.state.jarvis_instances.pop(user_id)
        app.state.locks.pop(user_id)
        client.post("/auth/logout")
        assert client.post("/auth/login", json={"username": "historypersist", "password": "password-123"}).status_code == 200
        history = client.get("/api/core/history?session=main")
        assert history.status_code == 200
        assert any(item["text"] == "Guarde esta conversa" for item in history.json()["items"])
