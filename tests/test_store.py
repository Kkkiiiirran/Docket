from pathlib import Path

import pytest

from docket.state.store import Store


def test_schema_applies_on_connect(tmp_path: Path):
    db = tmp_path / "phase0.db"
    store = Store(str(db))
    conn = store.connect()
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert "events" in tables


def test_reset_clears_rows(tmp_path: Path):
    db = tmp_path / "phase0.db"
    store = Store(str(db))
    conn = store.connect()
    conn.execute(
        """
        INSERT INTO events (id, ts, type, actor_id, task_id, inputs, outputs)
        VALUES ('event-1', '2026-01-01T00:00:00+00:00', 'run.started',
                'actor-1', NULL, '{}', '{}')
        """
    )
    conn.commit()
    store.reset()
    count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    assert count == 0


def test_postgres_url_is_refused():
    store = Store("postgresql://localhost/docket")
    with pytest.raises(NotImplementedError):
        store.connect()
