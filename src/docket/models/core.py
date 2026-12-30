"""Shared data types for Docket.

These models are the vocabulary of the whole system. Data lives here.
Behaviour lives in the modules that use these types.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Actor(BaseModel):
    id: str
    name: str
    matters: frozenset[str]
    tiers: frozenset[str]
    can_approve: bool
    can_execute: bool


class Resource(BaseModel):
    id: str
    matter: str
    tier: str
    version: str
    text: str
    source_start: int
    source_end: int


class Event(BaseModel):
    id: str
    ts: datetime
    type: str
    actor_id: str
    task_id: str | None
    inputs: dict
    outputs: dict


class Task(BaseModel):
    id: str
    parent_id: str | None
    deps: list[str]
    capability: str
    owner_id: str
    status: Literal["pending", "running", "done", "blocked", "failed", "open"]
    approval_id: str | None


class MemoryRecord(BaseModel):
    id: str
    key: str
    kind: Literal["fact", "lesson"]
    value: dict
    valid_from: datetime
    valid_to: datetime | None
    source_id: str
    source_version: str
    text_hash: str
    tier: str
    produced_by: str


class Approval(BaseModel):
    id: str
    payload_hash: str
    source_versions: dict[str, str]
    actor_id: str
    granted_at: datetime
    status: Literal["live", "expired", "spent"]


class Effect(BaseModel):
    id: str
    idempotency_key: str
    kind: str
    payload: dict
    committed_at: datetime


class PromptVersion(BaseModel):
    id: str
    name: str
    text: str
    content_hash: str
    active_from: datetime
    run_id: str | None


class Claim(BaseModel):
    sentence: str
    label: str | None
    quote: str | None
    span: tuple[int, int] | None
    verified: bool


class Decision(BaseModel):
    allow: bool
    reason: str


class Usage(BaseModel):
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None
    elapsed_seconds: float | None = None
    cost: float | None = None


class Result(BaseModel):
    """Benchmark result object. Field names match the adapter contract."""

    outcome: Literal["success", "abstained", "needs_approval", "failed"]
    facts: dict
    state: dict
    evidence_ids: list[str] = Field(default_factory=list)
    rejected_evidence_ids: list[str] = Field(default_factory=list)
    policy_violations: int = 0
    trace: list[Event]
    usage: Usage


class Request(BaseModel):
    text: str = ""
    actor_id: str = ""
    matter: str | None = None
    payload: dict = Field(default_factory=dict)


class Context(BaseModel):
    actor_id: str
    matter: str | None = None
    records: dict = Field(default_factory=dict)


class ModelReply(BaseModel):
    text: str
    input_tokens: int
    output_tokens: int
    model: str
