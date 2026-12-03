from fastapi.testclient import TestClient

from openjarvis.jarvis_core import web


def test_login_page_and_signed_session(monkeypatch):
    monkeypatch.setattr(web, "WEB_USERNAME", "jarvis")
    monkeypatch.setattr(web, "WEB_PASSWORD", "test-password")
    monkeypatch.setattr(web, "DEPLOYMENT_MODE", "online")
    client = TestClient(web.app, base_url="https://testserver")

    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    response = client.get("/login")
    assert response.status_code == 200
    assert "IDENTIFICAÇÃO DO OPERADOR" in response.text

    response = client.post(
        "/auth/login",
        json={"username": "jarvis", "password": "wrong", "remember": False},
    )
    assert response.status_code == 401

    response = client.post(
        "/auth/login",
        json={"username": "jarvis", "password": "test-password", "remember": True},
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "jarvis_session=" in cookie
    assert "httponly" in cookie.lower()
    assert "secure" in cookie.lower()
    assert "max-age=2592000" in cookie.lower()

    response = client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert "Command Center" in response.text

    response = client.post("/auth/logout")
    assert response.status_code == 200

    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
