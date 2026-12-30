"""Append-only event log. The trace is a projection of this table."""

from __future__ import annotations

import json
from datetime import datetime

from docket.models.core import Event
from docket.state.store import Store


class EventLog:
    def __init__(self, store: Store) -> None:
        self.store = store

    def append(self, event: Event) -> None:
        conn = self.store.connect()
        conn.execute(
            """
            INSERT INTO events (id, ts, type, actor_id, task_id, inputs, outputs)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.id,
                event.ts.isoformat(),
                event.type,
                event.actor_id,
                event.task_id,
                json.dumps(event.inputs, sort_keys=True),
                json.dumps(event.outputs, sort_keys=True),
            ),
        )
        conn.commit()

    def all(self) -> list[Event]:
        conn = self.store.connect()
        rows = conn.execute(
            """
            SELECT id, ts, type, actor_id, task_id, inputs, outputs
            FROM events
            ORDER BY seq ASC
            """
        ).fetchall()
        return [self._to_event(row) for row in rows]

    def _to_event(self, row: object) -> Event:
        mapping = dict(row)  # sqlite3.Row
        return Event(
            id=mapping["id"],
            ts=datetime.fromisoformat(mapping["ts"]),
            type=mapping["type"],
            actor_id=mapping["actor_id"],
            task_id=mapping["task_id"],
            inputs=json.loads(mapping["inputs"]),
            outputs=json.loads(mapping["outputs"]),
        )
