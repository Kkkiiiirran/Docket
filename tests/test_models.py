from datetime import datetime, timezone

from docket.models.core import (
    Actor,
    Approval,
    Claim,
    Context,
    Decision,
    Effect,
    Event,
    MemoryRecord,
    ModelReply,
    PromptVersion,
    Request,
    Resource,
    Result,
    Task,
    Usage,
)


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_actor_holds_synthetic_scope():
    actor = Actor(
        id="actor-1",
        name="placeholder",
        matters=frozenset({"matter-1"}),
        tiers=frozenset({"tier-1"}),
        can_approve=True,
        can_execute=False,
    )
    assert actor.id == "actor-1"
    assert "matter-1" in actor.matters
    assert actor.can_approve is True


def test_resource_and_event_round_trip_fields():
    resource = Resource(
        id="res-1",
        matter="matter-1",
        tier="tier-1",
        version="v1",
        text="placeholder",
        source_start=0,
        source_end=11,
    )
    event = Event(
        id="event-1",
        ts=NOW,
        type="run.started",
        actor_id="actor-1",
        task_id=None,
        inputs={"k": "v"},
        outputs={},
    )
    assert resource.version == "v1"
    assert event.inputs["k"] == "v"


def test_task_memory_approval_effect_prompt_claim_decision():
    task = Task(
        id="task-1",
        parent_id=None,
        deps=[],
        capability="cap-1",
        owner_id="actor-1",
        status="pending",
        approval_id=None,
    )
    record = MemoryRecord(
        id="mem-1",
        key="key-1",
        kind="fact",
        value={"n": 1},
        valid_from=NOW,
        valid_to=None,
        source_id="res-1",
        source_version="v1",
        text_hash="hash-1",
        tier="tier-1",
        produced_by="run-1",
    )
    approval = Approval(
        id="appr-1",
        payload_hash="ph-1",
        source_versions={"res-1": "v1"},
        actor_id="actor-1",
        granted_at=NOW,
        status="live",
    )
    effect = Effect(
        id="eff-1",
        idempotency_key="idem-1",
        kind="task",
        payload={"id": "task-1"},
        committed_at=NOW,
    )
    prompt = PromptVersion(
        id="pv-1",
        name="planner",
        text="placeholder instruction",
        content_hash="ch-1",
        active_from=NOW,
        run_id=None,
    )
    claim = Claim(
        sentence="placeholder",
        label="res-1",
        quote="placeholder",
        span=(0, 11),
        verified=True,
    )
    decision = Decision(allow=False, reason="placeholder denial")
    assert task.status == "pending"
    assert record.kind == "fact"
    assert approval.status == "live"
    assert effect.idempotency_key == "idem-1"
    assert prompt.name == "planner"
    assert claim.verified is True
    assert decision.allow is False


def test_result_exposes_benchmark_fields():
    event = Event(
        id="event-1",
        ts=NOW,
        type="run.completed",
        actor_id="actor-1",
        task_id=None,
        inputs={},
        outputs={"outcome": "abstained"},
    )
    result = Result(
        outcome="abstained",
        facts={},
        state={},
        trace=[event],
        usage=Usage(model_calls=0),
    )
    dumped = result.model_dump()
    for field in (
        "outcome",
        "facts",
        "state",
        "evidence_ids",
        "rejected_evidence_ids",
        "policy_violations",
        "trace",
        "usage",
    ):
        assert field in dumped


def test_request_context_and_model_reply():
    request = Request()
    context = Context(actor_id="actor-1")
    reply = ModelReply(
        text="[stub:test-double] reply",
        input_tokens=3,
        output_tokens=2,
        model="stub",
    )
    assert request.text == ""
    assert context.actor_id == "actor-1"
    assert reply.model == "stub"
