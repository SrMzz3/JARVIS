from fastapi.testclient import TestClient

from openjarvis.jarvis_core import web


def test_mobile_pwa_assets_are_public_and_scoped():
    client = TestClient(web.app)

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    data = manifest.json()
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"
    assert data["icons"][0]["src"] == "/assets/mobile-icon-192.png"

    worker = client.get("/sw.js", follow_redirects=False)
    assert worker.status_code == 200
    assert worker.headers["service-worker-allowed"] == "/"
    assert "auth/" in worker.text
    assert "api/" in worker.text

    offline = client.get("/offline.html", follow_redirects=False)
    assert offline.status_code == 200
    assert "Sem conexão com o núcleo" in offline.text


def test_mobile_pwa_icons_are_public():
    client = TestClient(web.app)
    for path in ("/assets/mobile-icon-192.png", "/assets/mobile-icon-512.png"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
