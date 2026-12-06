from types import SimpleNamespace

from fastapi.testclient import TestClient

from openjarvis.jarvis_core import web


def test_registration_login_cookie_and_logout(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    import threading

    web.app.state.runtimes = {}
    web.app.state.runtime_lock = threading.RLock()
    web.app.state.jarvis_instances = {}
    web.app.state.locks = {}
    client = TestClient(web.app, base_url="https://testserver")

    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/login").status_code == 200
    assert client.get("/auth/session").json() == {"authenticated": False, "cookie_present": False, "session_found": False, "backend": "local", "active_sessions": 0, "database_fingerprint": None}

    weak = client.post("/auth/register", json={"username": "abc", "password": "short"})
    assert weak.status_code == 422
    created = client.post(
        "/auth/register",
        json={"username": "operador", "password": "senha-segura-123", "remember": True},
    )
    assert created.status_code == 200
    cookie = created.headers["set-cookie"].lower()
    assert (
        "jarvis_session=" in cookie and "httponly" in cookie and "secure" not in cookie
    )
    assert "max-age=2592000" in cookie
    assert client.get("/", follow_redirects=False).status_code == 200
    assert client.get("/auth/session").json() == {"authenticated": True, "cookie_present": True, "session_found": True, "backend": "local", "active_sessions": 1, "database_fingerprint": None}

    duplicate = client.post(
        "/auth/register", json={"username": "OPERADOR", "password": "outra-senha-123"}
    )
    assert duplicate.status_code == 409
    client.post("/auth/logout")
    assert client.get("/auth/session").json() == {"authenticated": False, "cookie_present": False, "session_found": False, "backend": "local", "active_sessions": 0, "database_fingerprint": None}
    assert client.get("/", follow_redirects=False).status_code == 303

    wrong = client.post(
        "/auth/login", json={"username": "operador", "password": "senha-errada-123"}
    )
    assert wrong.status_code == 401
    logged = client.post(
        "/auth/login", json={"username": "operador", "password": "senha-segura-123"}
    )
    assert logged.status_code == 200
    assert client.get("/api/core/status").status_code == 200


def test_user_runtime_database_paths_are_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    with TestClient(web.app, base_url="http://testserver") as client:
        one = client.post(
            "/auth/register", json={"username": "userone", "password": "password-one"}
        )
        assert one.status_code == 200
        user_one = web._authenticated_user(
            SimpleNamespace(
                cookies={"jarvis_session": client.cookies.get("jarvis_session")}
            )
        )
        client.post("/auth/logout")
        two = client.post(
            "/auth/register", json={"username": "usertwo", "password": "password-two"}
        )
        assert two.status_code == 200
        user_two = web._authenticated_user(
            SimpleNamespace(
                cookies={"jarvis_session": client.cookies.get("jarvis_session")}
            )
        )
        assert user_one != user_two
        monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
        request_one = SimpleNamespace(state=SimpleNamespace(user_id=user_one))
        request_two = SimpleNamespace(state=SimpleNamespace(user_id=user_two))
        runtime_one = web._user_runtime(request_one)
        runtime_two = web._user_runtime(request_two)
        assert runtime_one.db.path != runtime_two.db.path


def test_oauth_callback_and_database_health_are_publicly_reachable(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    with TestClient(web.app, base_url="https://testserver") as client:
        # These routes must reach their own validation rather than being
        # intercepted by the session middleware with HTTP 401.
        callback = client.get("/oauth/callback?state=unknown&error=access_denied")
        assert callback.status_code == 400
        assert "OAuth" in callback.json()["detail"]
        database = client.get("/health/database")
        assert database.status_code == 503
        assert "DATABASE_URL" in database.json()["detail"]


def test_oauth_callback_completes_without_browser_session_cookie(monkeypatch, tmp_path):
    import time

    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    saved = []
    monkeypatch.setattr(
        web,
        "_oauth_provider_config",
        lambda provider: {
            "client_id": "test-client",
            "client_secret": "test-secret",
            "auth_url": "https://provider.example/authorize",
            "token_url": "https://provider.example/token",
        },
    )
    monkeypatch.setattr(
        web,
        "_save_integration_token",
        lambda user, provider, token: saved.append((user, provider, token)),
    )

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"access_token": "fake-access-token", "expires_in": 3600}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(web.httpx, "Client", FakeClient)
    with web._auth_connection() as conn:
        conn.execute(
            "INSERT INTO oauth_states(state,user_id,provider,"
            "expires_at) VALUES(?,?,?,?)",
            ("single-use-state", "user-123", "github", int(time.time()) + 600),
        )

    with TestClient(web.app, base_url="https://testserver") as client:
        response = client.get(
            "/oauth/callback?code=fake-code&state=single-use-state",
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"].startswith(
        "https://srmzz3.github.io/JARVIS-Mobile/?"
    )
    assert "connected=github" in response.headers["location"]
    assert saved and saved[0][0:2] == ("user-123", "github")
    assert saved[0][2]["access_token"] == "fake-access-token"
