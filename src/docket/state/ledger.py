"""Approval and effect ledgers."""

from __future__ import annotations

import json
from datetime import datetime

from docket.models.core import Approval, Effect
from docket.state.store import Store


class ApprovalLedger:
    def __init__(self, store: Store) -> None:
        self.store = store

    def grant(self, approval: Approval) -> None:
        conn = self.store.connect()
        conn.execute(
            """
            INSERT INTO approvals (
                id, payload_hash, source_versions, actor_id, granted_at, status
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                approval.id,
                approval.payload_hash,
                json.dumps(approval.source_versions, sort_keys=True),
                approval.actor_id,
                approval.granted_at.isoformat(),
                approval.status,
            ),
        )
        conn.commit()

    def get(self, approval_id: str) -> Approval | None:
        conn = self.store.connect()
        row = conn.execute(
            "SELECT * FROM approvals WHERE id = ?",
            (approval_id,),
        ).fetchone()
        if row is None:
            return None
        return self._to_approval(row)

    def list_live(self) -> list[Approval]:
        conn = self.store.connect()
        rows = conn.execute(
            "SELECT * FROM approvals WHERE status = 'live' ORDER BY granted_at ASC"
        ).fetchall()
        return [self._to_approval(row) for row in rows]

    def current(self, payload_hash: str) -> Approval | None:
        conn = self.store.connect()
        row = conn.execute(
            """
            SELECT * FROM approvals
            WHERE payload_hash = ? AND status = 'live'
            ORDER BY granted_at DESC
            """,
            (payload_hash,),
        ).fetchone()
        if row is None:
            return None
        return self._to_approval(row)

    def expire(self, approval_id: str) -> None:
        conn = self.store.connect()
        conn.execute(
            "UPDATE approvals SET status = 'expired' WHERE id = ?",
            (approval_id,),
        )
        conn.commit()

    def _to_approval(self, row: object) -> Approval:
        mapping = dict(row)
        return Approval(
            id=mapping["id"],
            payload_hash=mapping["payload_hash"],
            source_versions=json.loads(mapping["source_versions"]),
            actor_id=mapping["actor_id"],
            granted_at=datetime.fromisoformat(mapping["granted_at"]),
            status=mapping["status"],
        )


class EffectLedger:
    def __init__(self, store: Store) -> None:
        self.store = store

    def seen(self, idempotency_key: str) -> Effect | None:
        conn = self.store.connect()
        row = conn.execute(
            "SELECT * FROM effects WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if row is None:
            return None
        mapping = dict(row)
        return Effect(
            id=mapping["id"],
            idempotency_key=mapping["idempotency_key"],
            kind=mapping["kind"],
            payload=json.loads(mapping["payload"]),
            committed_at=datetime.fromisoformat(mapping["committed_at"]),
        )

    def list_all(self) -> list[Effect]:
        conn = self.store.connect()
        rows = conn.execute("SELECT * FROM effects ORDER BY committed_at ASC").fetchall()
        found: list[Effect] = []
        for row in rows:
            mapping = dict(row)
            found.append(
                Effect(
                    id=mapping["id"],
                    idempotency_key=mapping["idempotency_key"],
                    kind=mapping["kind"],
                    payload=json.loads(mapping["payload"]),
                    committed_at=datetime.fromisoformat(mapping["committed_at"]),
                )
            )
        return found

    def commit(self, effect: Effect) -> None:
        if self.seen(effect.idempotency_key) is not None:
            return
        conn = self.store.connect()
        conn.execute(
            """
            INSERT INTO effects (id, idempotency_key, kind, payload, committed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                effect.id,
                effect.idempotency_key,
                effect.kind,
                json.dumps(effect.payload, sort_keys=True),
                effect.committed_at.isoformat(),
            ),
        )
        conn.commit()
