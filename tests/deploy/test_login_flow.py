from fastapi.testclient import TestClient
from types import SimpleNamespace

from openjarvis.jarvis_core import web


def test_registration_login_cookie_and_logout(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "online")
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    import threading
    web.app.state.runtimes = {}
    web.app.state.runtime_lock = threading.RLock()
    web.app.state.jarvis_instances = {}
    web.app.state.locks = {}
    client = TestClient(web.app, base_url="https://testserver")

    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/login").status_code == 200

    weak = client.post("/auth/register", json={"username": "abc", "password": "short"})
    assert weak.status_code == 422
    created = client.post("/auth/register", json={"username": "operador", "password": "senha-segura-123", "remember": True})
    assert created.status_code == 200
    cookie = created.headers["set-cookie"].lower()
    assert "jarvis_session=" in cookie and "httponly" in cookie and "secure" in cookie
    assert "max-age=2592000" in cookie
    assert client.get("/", follow_redirects=False).status_code == 200

    duplicate = client.post("/auth/register", json={"username": "OPERADOR", "password": "outra-senha-123"})
    assert duplicate.status_code == 409
    client.post("/auth/logout")
    assert client.get("/", follow_redirects=False).status_code == 303

    wrong = client.post("/auth/login", json={"username": "operador", "password": "senha-errada-123"})
    assert wrong.status_code == 401
    logged = client.post("/auth/login", json={"username": "operador", "password": "senha-segura-123"})
    assert logged.status_code == 200
    assert client.get("/api/core/status").status_code == 200


def test_user_runtime_database_paths_are_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "_auth_db_path", lambda: tmp_path / "accounts.sqlite3")
    with TestClient(web.app, base_url="http://testserver") as client:
        one = client.post("/auth/register", json={"username": "userone", "password": "password-one"})
        assert one.status_code == 200
        user_one = web._authenticated_user(SimpleNamespace(cookies={"jarvis_session": client.cookies.get("jarvis_session")}))
        client.post("/auth/logout")
        two = client.post("/auth/register", json={"username": "usertwo", "password": "password-two"})
        assert two.status_code == 200
        user_two = web._authenticated_user(SimpleNamespace(cookies={"jarvis_session": client.cookies.get("jarvis_session")}))
        assert user_one != user_two
        monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
        request_one = SimpleNamespace(state=SimpleNamespace(user_id=user_one))
        request_two = SimpleNamespace(state=SimpleNamespace(user_id=user_two))
        runtime_one = web._user_runtime(request_one)
        runtime_two = web._user_runtime(request_two)
        assert runtime_one.db.path != runtime_two.db.path
