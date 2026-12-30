from datetime import datetime, timezone
from pathlib import Path

from docket.models.core import Actor, MemoryRecord
from docket.state.memory import MemoryStore
from docket.state.store import Store


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
LATER = datetime(2026, 1, 2, tzinfo=timezone.utc)


def _actor() -> Actor:
    return Actor(
        id="actor-1",
        name="placeholder",
        matters=frozenset({"A"}),
        tiers=frozenset({"matter_shared", "team_internal", "lawyer_private"}),
        can_approve=False,
        can_execute=True,
    )


def _record(record_id: str, key: str, value: str, when: datetime) -> MemoryRecord:
    return MemoryRecord(
        id=record_id,
        key=key,
        kind="fact",
        value={"scalar": value},
        valid_from=when,
        valid_to=None,
        source_id="res-1",
        source_version="v1",
        text_hash="hash-1",
        tier="matter_shared",
        produced_by="run-1",
    )


def test_correction_closes_old_window(tmp_path: Path):
    store = Store(str(tmp_path / "memory.db"))
    memory = MemoryStore(store)
    memory.write(_record("mem-1", "hearing", "2027-01-01", NOW))
    memory.write(_record("mem-2", "hearing", "2027-01-02", LATER))
    live = memory.recall("hearing", _actor(), LATER)
    assert len(live) == 1
    assert live[0].value["scalar"] == "2027-01-02"
    old = memory.recall("hearing", _actor(), NOW)
    assert old[0].value["scalar"] == "2027-01-01"


def test_export_keeps_unrelated_keys(tmp_path: Path):
    store = Store(str(tmp_path / "memory.db"))
    memory = MemoryStore(store)
    memory.write(_record("mem-1", "hearing", "2027-01-01", NOW))
    memory.write(_record("mem-2", "fee", "5000", NOW))
    memory.write(_record("mem-3", "hearing", "2027-01-02", LATER))
    exported = memory.export(_actor())
    assert exported["hearing"] == "2027-01-02"
    assert exported["fee"] == "5000"


def test_reset_clears_memory(tmp_path: Path):
    store = Store(str(tmp_path / "memory.db"))
    memory = MemoryStore(store)
    memory.write(_record("mem-1", "hearing", "2027-01-01", NOW))
    store.reset()
    assert memory.export(_actor()) == {}
