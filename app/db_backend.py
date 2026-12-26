"""Small database adapter: SQLite for local use, PostgreSQL for hosted deployments."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator


class PostgresConnection:
    """Keep the web app's existing qmark SQL portable to psycopg 3."""

    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql: str, params=()):
        return self._connection.execute(sql.replace("?", "%s"), params)


@contextmanager
def connect_database() -> Iterator[object]:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        if not database_url.startswith(("postgresql://", "postgres://")):
            raise RuntimeError("DATABASE_URL must be a PostgreSQL connection URL.")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL is configured but psycopg is not installed. "
                "Install the project's requirements."
            ) from exc

        connection = psycopg.connect(database_url, row_factory=dict_row)
        try:
            yield PostgresConnection(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return

    connection = sqlite3.connect(
        os.getenv("DREAMVIDEO_SQLITE_PATH", ""),
        timeout=30,
    ) if os.getenv("DREAMVIDEO_SQLITE_PATH") else None
    if connection is None:
        # Caller supplies its own path through the compatibility helper below.
        raise RuntimeError("SQLite path was not configured for the database adapter.")
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def is_unique_violation(error: Exception) -> bool:
    if isinstance(error, sqlite3.IntegrityError):
        return True
    return getattr(error, "sqlstate", None) == "23505"
