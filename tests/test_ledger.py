from datetime import datetime, timezone
from pathlib import Path

from docket.models.core import Approval, Effect
from docket.state.ledger import ApprovalLedger, EffectLedger
from docket.state.store import Store


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_approval_current_and_expire(tmp_path: Path):
    store = Store(str(tmp_path / "ledger.db"))
    ledger = ApprovalLedger(store)
    ledger.grant(
        Approval(
            id="appr-1",
            payload_hash="ph-1",
            source_versions={"res-1": "v1"},
            actor_id="actor-1",
            granted_at=NOW,
            status="live",
        )
    )
    current = ledger.current("ph-1")
    assert current is not None
    assert current.id == "appr-1"
    ledger.expire("appr-1")
    assert ledger.current("ph-1") is None


def test_effect_commit_is_idempotent(tmp_path: Path):
    store = Store(str(tmp_path / "ledger.db"))
    ledger = EffectLedger(store)
    effect = Effect(
        id="eff-1",
        idempotency_key="idem-1",
        kind="task",
        payload={"id": "task-1"},
        committed_at=NOW,
    )
    ledger.commit(effect)
    ledger.commit(effect)
    seen = ledger.seen("idem-1")
    assert seen is not None
    assert seen.id == "eff-1"
