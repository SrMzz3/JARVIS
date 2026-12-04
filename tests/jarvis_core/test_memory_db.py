

def test_postgres_schema_is_isolated_per_user(tmp_path):
    from openjarvis.jarvis_core.memory.db import postgres_schema_for_path

    first = postgres_schema_for_path(tmp_path / "accounts" / "user-one" / "jarvis.db")
    second = postgres_schema_for_path(tmp_path / "accounts" / "user-two" / "jarvis.db")
    assert first.startswith("jarvis_u_")
    assert second.startswith("jarvis_u_")
    assert first != second
    assert len(first) <= 33


def test_postgres_connection_adapter_translates_qmark_placeholders():
    from openjarvis.jarvis_core.memory.db import _PostgresConnection

    assert _PostgresConnection._sql("SELECT * FROM history WHERE session=? LIMIT ?") == "SELECT * FROM history WHERE session=%s LIMIT %s"
