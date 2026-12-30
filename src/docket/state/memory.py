"""Memory rows with validity windows. A correction closes the old window."""

from __future__ import annotations

import json
from datetime import datetime

from docket.models.core import Actor, MemoryRecord
from docket.state.store import Store


class MemoryStore:
    def __init__(self, store: Store) -> None:
        self.store = store

    def write(self, record: MemoryRecord) -> None:
        conn = self.store.connect()
        live = conn.execute(
            """
            SELECT id, value FROM memory
            WHERE key = ? AND valid_to IS NULL
            """,
            (record.key,),
        ).fetchall()
        new_value = json.dumps(record.value, sort_keys=True)
        if any(row["value"] == new_value for row in live):
            return
        for row in live:
            conn.execute(
                "UPDATE memory SET valid_to = ? WHERE id = ?",
                (record.valid_from.isoformat(), row["id"]),
            )
        conn.execute(
            """
            INSERT INTO memory (
                id, key, kind, value, valid_from, valid_to,
                source_id, source_version, text_hash, tier, produced_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.key,
                record.kind,
                new_value,
                record.valid_from.isoformat(),
                None if record.valid_to is None else record.valid_to.isoformat(),
                record.source_id,
                record.source_version,
                record.text_hash,
                record.tier,
                record.produced_by,
            ),
        )
        conn.commit()

    def recall(self, key: str, actor: Actor, at: datetime) -> list[MemoryRecord]:
        conn = self.store.connect()
        rows = conn.execute(
            """
            SELECT * FROM memory
            WHERE key = ?
            ORDER BY valid_from ASC
            """,
            (key,),
        ).fetchall()
        found: list[MemoryRecord] = []
        stamp = at.isoformat()
        for row in rows:
            if row["tier"] not in actor.tiers:
                continue
            if row["valid_from"] > stamp:
                continue
            if row["valid_to"] is not None and row["valid_to"] <= stamp:
                continue
            found.append(self._to_record(row))
        return found

    def list_live(self, actor: Actor) -> list[MemoryRecord]:
        conn = self.store.connect()
        rows = conn.execute(
            "SELECT * FROM memory WHERE valid_to IS NULL"
        ).fetchall()
        found: list[MemoryRecord] = []
        for row in rows:
            if row["tier"] not in actor.tiers:
                continue
            found.append(self._to_record(row))
        return found

    def list_windows(self, actor: Actor) -> list[MemoryRecord]:
        """Live and superseded rows the actor may read."""
        conn = self.store.connect()
        rows = conn.execute(
            "SELECT * FROM memory ORDER BY valid_from ASC"
        ).fetchall()
        found: list[MemoryRecord] = []
        for row in rows:
            if row["tier"] not in actor.tiers:
                continue
            found.append(self._to_record(row))
        return found

    def export(self, actor: Actor) -> dict:
        """Scalar projection of live facts the actor may read."""
        conn = self.store.connect()
        rows = conn.execute(
            "SELECT * FROM memory WHERE valid_to IS NULL AND kind = 'fact'"
        ).fetchall()
        exported: dict = {}
        for row in rows:
            if row["tier"] not in actor.tiers:
                continue
            value = json.loads(row["value"])
            exported[row["key"]] = value.get("scalar", value)
        return exported

    def _to_record(self, row: object) -> MemoryRecord:
        mapping = dict(row)
        valid_to = mapping["valid_to"]
        return MemoryRecord(
            id=mapping["id"],
            key=mapping["key"],
            kind=mapping["kind"],
            value=json.loads(mapping["value"]),
            valid_from=datetime.fromisoformat(mapping["valid_from"]),
            valid_to=None if valid_to is None else datetime.fromisoformat(valid_to),
            source_id=mapping["source_id"],
            source_version=mapping["source_version"],
            text_hash=mapping["text_hash"],
            tier=mapping["tier"],
            produced_by=mapping["produced_by"],
        )
