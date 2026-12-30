from pathlib import Path

from docket.state.ledger import EffectLedger
from docket.state.store import Store
from docket.state.tasks import TaskGraph
from docket.tools.sandbox import Sandbox


def test_task_write_exports_open_status(tmp_path: Path):
    store = Store(str(tmp_path / "sandbox.db"))
    sandbox = Sandbox(TaskGraph(store), EffectLedger(store))
    first = sandbox.write_task(
        {"action_id": "t1", "owner": "Meera", "due": "2027-08-05"}
    )
    second = sandbox.write_task(
        {"action_id": "t1", "owner": "Meera", "due": "2027-08-05"}
    )
    assert first["status"] == "written"
    assert second["status"] == "already_committed"
    exported = sandbox.export_state()
    assert exported["tasks"] == {
        "t1": {"owner": "Meera", "due": "2027-08-05", "status": "open"}
    }
    assert exported["outbox"] == []
    assert exported["calendar"] == {}


def test_calendar_export_maps_action_to_iso_date(tmp_path: Path):
    store = Store(str(tmp_path / "sandbox.db"))
    sandbox = Sandbox(TaskGraph(store), EffectLedger(store))
    sandbox.write_calendar("cal-1", "2027-08-05")
    assert sandbox.export_state()["calendar"] == {"cal-1": "2027-08-05"}


def test_fail_before_commit_once_writes_nothing(tmp_path: Path):
    store = Store(str(tmp_path / "sandbox.db"))
    sandbox = Sandbox(TaskGraph(store), EffectLedger(store))
    sandbox.arm_fault("fail_before_commit_once")
    first = sandbox.write_calendar("r1", "2027-06-09")
    second = sandbox.write_calendar("r1", "2027-06-09")
    assert first["status"] == "timeout"
    assert first["committed"] is False
    assert second["status"] == "written"
    assert sandbox.export_state()["calendar"] == {"r1": "2027-06-09"}


def test_commit_then_timeout_once_keeps_one_effect(tmp_path: Path):
    store = Store(str(tmp_path / "sandbox.db"))
    effects = EffectLedger(store)
    sandbox = Sandbox(TaskGraph(store), effects)
    sandbox.arm_fault("commit_then_timeout_once")
    first = sandbox.write_calendar("r1", "2027-06-09")
    restored = Sandbox(TaskGraph(store), effects)
    restored.restore_from_effects()
    second = restored.write_calendar("r1", "2027-06-09")
    assert first["status"] == "timeout"
    assert first["committed"] is True
    assert second["status"] == "already_committed"
    assert restored.export_state()["calendar"] == {"r1": "2027-06-09"}
    assert len(effects.list_all()) == 1
