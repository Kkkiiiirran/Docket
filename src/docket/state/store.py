"""SQLite connection owner. PostgreSQL is a later seam, not wired here."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class Store:
    """Owns the connection. SQLite by default. A postgres URL is refused in Phase 0."""

    def __init__(self, url: str | None = None) -> None:
        self.url = url
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn

        target = self._sqlite_target()
        conn = sqlite3.connect(target, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema)
        conn.commit()
        self._conn = conn
        return conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def reset(self) -> None:
        """Clear stored rows so a new case starts from empty state."""
        conn = self.connect()
        for table in ("events", "memory", "tasks", "approvals", "effects"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()

    def _sqlite_target(self) -> str:
        if self.url is None or self.url == "":
            return ":memory:"

        lowered = self.url.lower()
        if lowered.startswith("postgres://") or lowered.startswith("postgresql://"):
            raise NotImplementedError(
                "PostgreSQL is not wired in Phase 0. Pass a sqlite path or omit the URL."
            )

        if lowered.startswith("sqlite:///"):
            return self.url[len("sqlite:///") :]
        if lowered.startswith("sqlite://"):
            return self.url[len("sqlite://") :]
        return self.url
