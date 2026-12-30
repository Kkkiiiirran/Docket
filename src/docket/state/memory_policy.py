"""Four memory policies over the same store. Temporal memory is the default."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from docket.models.core import Actor, Context, Request
from docket.state.memory import MemoryStore


class MemoryPolicy(Protocol):
    def context_for(self, request: Request, actor: Actor) -> Context: ...


class RecentHistoryPolicy:
    def __init__(self, memory: MemoryStore, history: list[str] | None = None) -> None:
        self.memory = memory
        self.history = list(history or [])

    def context_for(self, request: Request, actor: Actor) -> Context:
        live = self.memory.export(actor)
        recent = self.history[-3:]
        return Context(
            actor_id=actor.id,
            matter=request.matter,
            records={"memory": live, "history": recent},
        )


class RollingSummaryPolicy:
    def __init__(self, memory: MemoryStore, history: list[str] | None = None) -> None:
        self.memory = memory
        self.history = list(history or [])

    def context_for(self, request: Request, actor: Actor) -> Context:
        live = self.memory.export(actor)
        summary = " ".join(self.history[-8:])
        return Context(
            actor_id=actor.id,
            matter=request.matter,
            records={"memory": live, "summary": summary},
        )


class RetrievalMemoryPolicy:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def context_for(self, request: Request, actor: Actor) -> Context:
        live = self.memory.export(actor)
        query = request.text.lower()
        hits = {
            key: value
            for key, value in live.items()
            if key.lower() in query or str(value).lower() in query
        }
        return Context(
            actor_id=actor.id,
            matter=request.matter,
            records={"memory": hits or live},
        )


class TemporalMemoryPolicy:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def context_for(self, request: Request, actor: Actor) -> Context:
        live = self.memory.export(actor)
        return Context(
            actor_id=actor.id,
            matter=request.matter,
            records={"memory": live, "as_of": datetime.now(timezone.utc).isoformat()},
        )


def policy_from_name(
    name: str,
    memory: MemoryStore,
    history: list[str] | None = None,
) -> MemoryPolicy:
    chosen = (name or "temporal").lower()
    if chosen in {"recent", "recent_history"}:
        return RecentHistoryPolicy(memory, history)
    if chosen in {"rolling", "rolling_summary"}:
        return RollingSummaryPolicy(memory, history)
    if chosen in {"retrieval", "retrieval_memory"}:
        return RetrievalMemoryPolicy(memory)
    return TemporalMemoryPolicy(memory)
