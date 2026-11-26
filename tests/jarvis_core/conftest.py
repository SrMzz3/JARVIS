import pytest

from openjarvis.jarvis_core.memory import Database, Knowledge, TaskStore


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "jarvis.db")
    yield database
    database.close()


@pytest.fixture
def knowledge(db):
    return Knowledge(db)


@pytest.fixture
def tasks(db):
    return TaskStore(db)


import socket
from openjarvis.jarvis_core import Settings, open_runtime


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    return root.resolve()


@pytest.fixture
def make_runtime(tmp_path, workspace, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    opened = []

    def factory(autonomy="balanced", approver=None, extra_dirs=()):
        settings = Settings(
            home=tmp_path / "jc",
            allowed_dirs=(workspace, *map(lambda d: d.resolve(), extra_dirs)),
            autonomy=autonomy,
        )
        runtime = open_runtime(settings, approver=approver)
        opened.append(runtime)
        return runtime

    yield factory
    for runtime in opened:
        runtime.close()


@pytest.fixture
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("tentativa de acesso à rede")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
