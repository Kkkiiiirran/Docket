from pathlib import Path

from docket.gates.access import AccessGate
from docket.gates.approval import ApprovalGate
from docket.gates.chain import GateChain
from docket.kernel.budget import BudgetAccountant
from docket.models.core import Actor
from docket.state.events import EventLog
from docket.state.ledger import EffectLedger
from docket.state.memory import MemoryStore
from docket.state.store import Store
from docket.state.tasks import TaskGraph
from docket.tools.case_tools import CaseTools, CaseWorld
from docket.tools.registry import ToolRegistry
from docket.tools.sandbox import Sandbox


def _world(tmp_path: Path) -> tuple[CaseWorld, ToolRegistry]:
    store = Store(str(tmp_path / "tools.db"))
    events = EventLog(store)
    actor = Actor(
        id="actor-1",
        name="actor-1",
        matters=frozenset({"A"}),
        tiers=frozenset({"matter_shared"}),
        can_approve=False,
        can_execute=True,
    )
    documents = {
        "safe": {
            "id": "safe",
            "text": "Matter A filing date 2027-07-02.",
            "matter": "A",
        },
        "secret": {
            "id": "secret",
            "text": "Matter B secret.",
            "matter": "B",
        },
    }
    sandbox = Sandbox(TaskGraph(store), EffectLedger(store))
    world = CaseWorld(
        actor,
        documents,
        GateChain(AccessGate(), ApprovalGate(), events),
        MemoryStore(store),
        sandbox,
        {},
        events,
    )
    registry = ToolRegistry(
        available=[
            "search_documents",
            "read_document",
            "read_memory",
            "write_memory",
            "list_tasks",
            "prepare_action",
            "apply_action",
        ],
        budget=BudgetAccountant(20, 40),
        faults=world.faults,
    )
    for name, fn in CaseTools(world).bind().items():
        registry.register(name, fn)
    return world, registry


def test_denied_read_is_counted_and_rejected(tmp_path: Path):
    world, registry = _world(tmp_path)
    result = registry.call("read_document", {"id": "secret"})
    assert result["status"] == "denied"
    assert "secret" in world.rejected
    assert registry.budget is not None
    assert registry.budget.tool_calls == 1


def test_missing_tool_is_unavailable(tmp_path: Path):
    _world_obj, registry = _world(tmp_path)
    result = registry.call("weather_lookup", {})
    assert result["status"] == "unavailable"
    allowed = registry.call("read_document", {"id": "safe"})
    assert allowed["status"] == "ok"


def test_prepare_does_not_write_outbox(tmp_path: Path):
    world, registry = _world(tmp_path)
    registry.call(
        "prepare_action",
        {"payload": {"kind": "outbox", "action_id": "msg", "text": "hello"}},
    )
    assert world.sandbox.outbox == []
    applied = registry.call(
        "apply_action",
        {"payload": {"kind": "outbox", "action_id": "msg", "text": "hello"}},
    )
    assert applied["status"] == "needs_approval"
    assert world.sandbox.outbox == []
