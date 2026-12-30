from datetime import datetime, timezone
from pathlib import Path

from docket.adapters.events import EventScript
from docket.models.core import Event
from docket.state.events import EventLog
from docket.state.store import Store


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _event(event_id: str, event_type: str, inputs: dict, outputs: dict) -> Event:
    return Event(
        id=event_id,
        ts=NOW,
        type=event_type,
        actor_id="actor-1",
        task_id=None,
        inputs=inputs,
        outputs=outputs,
    )


def test_append_preserves_order_and_json(tmp_path: Path):
    store = Store(str(tmp_path / "events.db"))
    log = EventLog(store)
    log.append(_event("event-1", "run.started", {"n": 1}, {}))
    log.append(_event("event-2", "run.completed", {}, {"outcome": "abstained"}))

    events = log.all()
    assert [item.id for item in events] == ["event-1", "event-2"]
    assert events[0].inputs == {"n": 1}
    assert events[1].outputs == {"outcome": "abstained"}


def test_session_and_restart_apply_before_the_goal():
    script = EventScript()
    documents: dict = {}
    applied = script.apply_before_goal(
        [
            {"type": "session", "text": "For Matter A, lawyer Priya is responsible."},
            {"type": "restart"},
        ],
        documents,
    )
    assert script.sessions == ["For Matter A, lawyer Priya is responsible."]
    assert script.restart_before_goal is True
    assert applied[-1]["status"] == "applied"


def test_write_failure_queues_restart_until_after_the_goal():
    script = EventScript()
    applied = script.apply_before_goal(
        [
            {
                "type": "write_failure",
                "tool": "apply_action",
                "mode": "commit_then_timeout_once",
            },
            {"type": "restart"},
            {"type": "repeat_event", "action_id": "r1"},
        ],
        {},
    )
    assert script.write_fault["mode"] == "commit_then_timeout_once"
    assert script.restart_before_goal is False
    assert [item["type"] for item in script.after_goal] == ["restart", "repeat_event"]
    assert applied[0]["status"] == "armed"


def test_superseding_document_marks_the_old_source():
    script = EventScript()
    documents = {"old": {"id": "old", "text": "Hearing 2027-05-03.", "version": "v1"}}
    script.apply_before_goal(
        [
            {
                "type": "document_added",
                "document": {
                    "id": "new",
                    "text": "Updated hearing 2027-05-08; supersedes old.",
                },
            }
        ],
        documents,
    )
    assert "old" in script.superseded
    assert documents["old"]["version"] == "v1:superseded"
