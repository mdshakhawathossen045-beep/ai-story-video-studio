from app.db_backend import PostgresConnection, is_unique_violation


class FakeConnection:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params):
        self.calls.append((sql, params))
        return "cursor"


def test_postgres_adapter_converts_qmark_parameters():
    raw = FakeConnection()
    adapter = PostgresConnection(raw)
    result = adapter.execute(
        "SELECT * FROM projects WHERE id=? AND user_id=?",
        ("project-1", "user-1"),
    )
    assert result == "cursor"
    assert raw.calls == [
        ("SELECT * FROM projects WHERE id=%s AND user_id=%s", ("project-1", "user-1"))
    ]


def test_sqlite_unique_violation_is_recognized():
    import sqlite3

    assert is_unique_violation(sqlite3.IntegrityError("duplicate"))


def test_postgres_unique_violation_is_recognized():
    class DuplicateKey(Exception):
        sqlstate = "23505"

    assert is_unique_violation(DuplicateKey("duplicate"))
