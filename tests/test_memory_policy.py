from datetime import datetime, timezone
from pathlib import Path

from docket.models.core import Actor, MemoryRecord, Request
from docket.state.memory import MemoryStore
from docket.state.memory_policy import (
    RecentHistoryPolicy,
    RetrievalMemoryPolicy,
    RollingSummaryPolicy,
    TemporalMemoryPolicy,
    policy_from_name,
)
from docket.state.store import Store

ACTOR = Actor(
    id="actor-1",
    name="actor-1",
    matters=frozenset({"A"}),
    tiers=frozenset({"matter_shared"}),
    can_approve=False,
    can_execute=True,
)
NOW = datetime(2026, 4, 6, tzinfo=timezone.utc)


def _memory(tmp_path: Path) -> MemoryStore:
    store = Store(str(tmp_path / "memory.db"))
    memory = MemoryStore(store)
    memory.write(
        MemoryRecord(
            id="m1",
            key="responsible",
            kind="fact",
            value={"scalar": "Priya"},
            valid_from=NOW,
            valid_to=None,
            source_id="session",
            source_version="v1",
            text_hash="h1",
            tier="matter_shared",
            produced_by="test",
        )
    )
    return memory


def test_temporal_policy_is_default(tmp_path: Path):
    memory = _memory(tmp_path)
    policy = policy_from_name("", memory)
    assert isinstance(policy, TemporalMemoryPolicy)
    context = policy.context_for(Request(text="recall", actor_id=ACTOR.id), ACTOR)
    assert context.records["memory"]["responsible"] == "Priya"


def test_recent_and_rolling_keep_history(tmp_path: Path):
    memory = _memory(tmp_path)
    history = ["one", "two", "three", "four"]
    recent = RecentHistoryPolicy(memory, history).context_for(
        Request(text="recall"), ACTOR
    )
    rolling = RollingSummaryPolicy(memory, history).context_for(
        Request(text="recall"), ACTOR
    )
    assert recent.records["history"] == ["two", "three", "four"]
    assert "four" in rolling.records["summary"]


def test_retrieval_policy_filters_by_query(tmp_path: Path):
    memory = _memory(tmp_path)
    context = RetrievalMemoryPolicy(memory).context_for(
        Request(text="who is responsible"), ACTOR
    )
    assert context.records["memory"]["responsible"] == "Priya"
