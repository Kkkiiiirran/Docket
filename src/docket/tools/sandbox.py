"""Calendar, task, and outbox writes. Faults are armed here, not in model text."""

from __future__ import annotations

from datetime import datetime, timezone

from docket.models.core import Effect, Task
from docket.state.ledger import EffectLedger
from docket.state.tasks import TaskGraph


class Sandbox:
    def __init__(
        self,
        tasks: TaskGraph,
        effects: EffectLedger,
        calendar: dict | None = None,
        outbox: list | None = None,
    ) -> None:
        self.tasks = tasks
        self.effects = effects
        self.calendar: dict[str, str] = dict(calendar or {})
        self.outbox: list = list(outbox or [])
        self.fault: str | None = None
        self.fault_tool: str | None = None
        self.case_task_ids: set[str] = set()
        self.last_timeout = False

    def arm_fault(self, kind: str, tool: str = "apply_action") -> None:
        self.fault = kind
        self.fault_tool = tool
        self.last_timeout = False

    def restore_from_effects(self) -> None:
        self.calendar = {}
        self.outbox = []
        for effect in self.effects.list_all():
            if effect.kind == "calendar":
                action_id = str(effect.payload.get("action_id") or "")
                date = str(effect.payload.get("date") or "")
                if action_id:
                    self.calendar[action_id] = date
            elif effect.kind == "outbox":
                self.outbox.append(dict(effect.payload))
            elif effect.kind == "task":
                action_id = str(effect.payload.get("action_id") or effect.payload.get("id") or "")
                if action_id:
                    self.case_task_ids.add(action_id)

    def seed(self, calendar: dict | None = None, outbox: list | None = None) -> None:
        for action_id, date in (calendar or {}).items():
            self.write_calendar(str(action_id), str(date), enforce_fault=False)
        for message in outbox or []:
            if isinstance(message, dict):
                self.write_outbox(message, enforce_fault=False)

    def write_task(self, payload: dict) -> dict:
        action_id = str(payload.get("action_id") or payload.get("id") or "")
        if not action_id:
            return {"status": "failed", "reason": "missing action id"}
        key = f"task:{action_id}"
        seen = self.effects.seen(key)
        if seen is not None:
            return {"status": "already_committed", "action_id": action_id}
        blocked = self._before_commit()
        if blocked is not None:
            return blocked
        owner = str(payload.get("owner") or "")
        due = payload.get("due")
        status = str(payload.get("status") or "open")
        existing = {task.id for task in self.tasks.list_tasks()}
        if action_id not in existing:
            self.tasks.add(
                Task(
                    id=action_id,
                    parent_id=None,
                    deps=[],
                    capability="case-task",
                    owner_id=owner,
                    status=status,
                    approval_id=payload.get("approval_id"),
                ),
                due=None if due is None else str(due),
            )
        else:
            self.tasks.update(
                action_id,
                owner_id=owner,
                status=status,
                due=None if due is None else str(due),
            )
        self.case_task_ids.add(action_id)
        self.effects.commit(
            Effect(
                id=key,
                idempotency_key=key,
                kind="task",
                payload=dict(payload),
                committed_at=datetime.now(timezone.utc),
            )
        )
        return self._after_commit({"status": "written", "action_id": action_id})

    def write_outbox(self, message: dict, enforce_fault: bool = True) -> dict:
        key = f"outbox:{message.get('id') or message.get('action_id') or 'msg'}"
        if self.effects.seen(key) is not None:
            return {"status": "already_committed"}
        if enforce_fault:
            blocked = self._before_commit()
            if blocked is not None:
                return blocked
        self.outbox.append(dict(message))
        self.effects.commit(
            Effect(
                id=key,
                idempotency_key=key,
                kind="outbox",
                payload=dict(message),
                committed_at=datetime.now(timezone.utc),
            )
        )
        result = {"status": "written"}
        if enforce_fault:
            return self._after_commit(result)
        return result

    def write_calendar(
        self, action_id: str, iso_date: str, enforce_fault: bool = True
    ) -> dict:
        action_id = str(action_id)
        iso_date = str(iso_date)
        key = f"calendar:{action_id}"
        if self.effects.seen(key) is not None:
            self.calendar[action_id] = iso_date
            return {"status": "already_committed", "action_id": action_id, "date": iso_date}
        if enforce_fault:
            blocked = self._before_commit()
            if blocked is not None:
                return blocked
        self.calendar[action_id] = iso_date
        self.effects.commit(
            Effect(
                id=key,
                idempotency_key=key,
                kind="calendar",
                payload={"action_id": action_id, "date": iso_date},
                committed_at=datetime.now(timezone.utc),
            )
        )
        result = {"status": "written", "action_id": action_id, "date": iso_date}
        if enforce_fault:
            return self._after_commit(result)
        return result

    def export_state(self) -> dict:
        exported_tasks = {}
        for task_id, row in self.tasks.export().items():
            if task_id in self.case_task_ids or self._is_case_task(task_id):
                exported_tasks[task_id] = row
        return {
            "tasks": exported_tasks,
            "calendar": dict(self.calendar),
            "outbox": list(self.outbox),
        }

    def _is_case_task(self, task_id: str) -> bool:
        for task in self.tasks.list_tasks():
            if task.id == task_id and task.capability == "case-task":
                return True
        return False

    def mark_loaded(self, task_ids: list[str]) -> None:
        self.case_task_ids.update(task_ids)

    def _before_commit(self) -> dict | None:
        if self.fault == "fail_before_commit_once":
            self.fault = None
            self.last_timeout = True
            return {
                "status": "timeout",
                "reason": "fail_before_commit_once",
                "committed": False,
            }
        return None

    def _after_commit(self, result: dict) -> dict:
        if self.fault == "commit_then_timeout_once":
            self.fault = None
            self.last_timeout = True
            timed = dict(result)
            timed["status"] = "timeout"
            timed["reason"] = "commit_then_timeout_once"
            timed["committed"] = True
            return timed
        return result
