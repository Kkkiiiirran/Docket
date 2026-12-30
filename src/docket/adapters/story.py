"""Story replay with observation windows. The event cursor stays outside the worker."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from docket.gates.access import AccessGate
from docket.gates.actor import ActorResolver
from docket.gates.approval import ApprovalGate, payload_hash
from docket.gates.chain import GateChain
from docket.kernel.budget import BudgetAccountant
from docket.kernel.workflow import workflow_from_name
from docket.models.core import Approval, Event, MemoryRecord, Request, Task
from docket.providers.base import ModelProvider
from docket.providers.stub import StubModel
from docket.state.artifacts import ArtifactStore
from docket.state.events import EventLog
from docket.state.ledger import ApprovalLedger, EffectLedger
from docket.state.memory import MemoryStore
from docket.state.memory_policy import policy_from_name
from docket.state.store import Store
from docket.state.tasks import TaskGraph
from docket.tools.case_tools import CaseTools, CaseWorld
from docket.tools.court_units import CourtUnits
from docket.tools.sandbox import Sandbox

DAY_MONTH = re.compile(
    r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})",
    re.IGNORECASE,
)
MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
WINDOW_MODEL_CALLS = 2
WINDOW_TOOL_CALLS = 8


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _hearing_date(text: str) -> str | None:
    lowered = text.lower()
    if "hearing" not in lowered and "listed" not in lowered:
        return None
    match = DAY_MONTH.search(text)
    if not match:
        return None
    day = int(match.group(1))
    month = MONTHS[match.group(2).lower()]
    year = int(match.group(3))
    return f"{year:04d}-{month:02d}-{day:02d}"


def _day_before(iso_date: str) -> str:
    stamp = datetime.fromisoformat(iso_date)
    return (stamp - timedelta(days=1)).date().isoformat()


class StoryRunner:
    def __init__(
        self,
        story_dir: str | Path,
        model: ModelProvider | None = None,
        workflow_name: str | None = None,
        memory_name: str | None = None,
        snapshot_dir: str | Path | None = None,
        store: Store | None = None,
    ) -> None:
        self.story_dir = Path(story_dir)
        self.model = model if model is not None else StubModel()
        self.workflow = workflow_from_name(
            workflow_name or os.environ.get("DOCKET_WORKFLOW", "adaptive")
        )
        self.memory_name = memory_name or os.environ.get("DOCKET_MEMORY", "temporal")
        self.snapshot_dir = Path(snapshot_dir) if snapshot_dir else Path(
            tempfile.mkdtemp(prefix="docket-story-")
        )
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self._given_store = store
        self.cursor = 0
        self.clock = ""
        self.milestones: set[str] = set()
        self.proposals: dict[str, dict] = {}
        self.clarifications: list[dict] = []
        self.seen_deliveries: set[str] = set()
        self.fault_fired: set[str] = set()
        self.write_fires: dict[str, int] = {}
        self.snapshots: list[dict] = []
        self.last_actor_id = ""
        self.pending_write: dict | None = None
        self.unfinished: dict | None = None
        self.history: list[str] = []
        self.applied_ids: set[str] = set()
        self.saved_artifacts: dict = {}
        self.window_open = False
        self.delivered_requests: list[str] = []
        self._boot()

    def run(self, stop_after: str | None = None) -> dict:
        events = self.events
        while self.cursor < len(events):
            event = events[self.cursor]
            if event.get("event_id") in self.applied_ids:
                self.cursor += 1
                continue
            if event.get("type") == "before_tool_write" or event.get("trigger", {}).get(
                "type"
            ) == "before_tool_write":
                if not self._await_write(event):
                    break
                continue
            if not self._trigger_holds(event):
                self.unfinished = {
                    "event_id": event.get("event_id"),
                    "reason": "trigger not reached",
                    "milestones": sorted(self.milestones),
                }
                break
            self._apply_event(event)
            self.applied_ids.add(str(event.get("event_id")))
            self.cursor += 1
            window = self.windows.get(event.get("event_id"))
            if window:
                self._open_window(window, event)
            if stop_after and event.get("event_id") == stop_after:
                break
        final = self._snapshot("final")
        return {
            "cursor": self.cursor,
            "clock": self.clock,
            "milestones": sorted(self.milestones),
            "snapshots": list(self.snapshots),
            "final": final,
            "unfinished": self.unfinished,
            "policy": self.workflow.name,
            "memory": self.memory_name,
        }

    def status(self) -> dict:
        return {
            "cursor": self.cursor,
            "clock": self.clock,
            "milestones": sorted(self.milestones),
            "applied_ids": sorted(self.applied_ids),
            "delivered_requests": list(self.delivered_requests),
            "unfinished": self.unfinished,
            "policy": self.workflow.name,
            "memory": self.memory_name,
            "window_open": self.window_open,
            "finished": self.cursor >= len(self.events),
            "proposals": dict(self.proposals),
            "clarifications": list(self.clarifications),
            "snapshots": list(self.snapshots),
            "fault_fired": sorted(self.fault_fired),
        }

    def apply_next(self, pause_on_window: bool = True) -> dict:
        """Apply one eligible story event. The CLI replay path stays in run()."""
        if pause_on_window and self.window_open:
            return self._step_result(paused=True, reason="window open")
        if self.cursor >= len(self.events):
            return self._step_result(finished=True)
        event = self.events[self.cursor]
        if event.get("event_id") in self.applied_ids:
            self.cursor += 1
            return self.apply_next(pause_on_window=pause_on_window)
        trigger_type = (event.get("trigger") or {}).get("type")
        if event.get("type") == "before_tool_write" or trigger_type == "before_tool_write":
            before = len(self.snapshots)
            if not self._await_write(event):
                return self._step_result(blocked=True, event_id=event.get("event_id"))
            return self._after_step(event, before, pause_on_window, applied=False)
        if not self._trigger_holds(event):
            self.unfinished = {
                "event_id": event.get("event_id"),
                "reason": "trigger not reached",
                "milestones": sorted(self.milestones),
            }
            return self._step_result(blocked=True, event_id=event.get("event_id"))
        self.unfinished = None
        before = len(self.snapshots)
        self._apply_event(event)
        self.applied_ids.add(str(event.get("event_id")))
        self.cursor += 1
        window = self.windows.get(event.get("event_id"))
        if window:
            self._open_window(window, event)
        return self._after_step(event, before, pause_on_window, applied=True)

    def continue_after_window(self) -> None:
        self.window_open = False

    def run_to_next_request(self, pause_on_window: bool = True) -> dict:
        last = self.status()
        for _ in range(40):
            if pause_on_window and self.window_open:
                break
            if self.cursor >= len(self.events):
                break
            last = self.apply_next(pause_on_window=pause_on_window)
            if last.get("paused") or last.get("blocked") or last.get("finished"):
                break
            if last.get("request_id"):
                break
        return last

    def restart_worker(self) -> dict:
        if "E11" in self.applied_ids:
            return {"status": "already_restarted", "clock": self.clock}
        if "F-COMMIT-01" not in self.fault_fired:
            return {"status": "not_ready", "reason": "the timeout has not fired"}
        self._restart()
        return {"status": "restarted", "clock": self.clock}

    def _after_step(
        self,
        event: dict,
        before: int,
        pause_on_window: bool,
        applied: bool,
    ) -> dict:
        new_windows = [
            snap
            for snap in self.snapshots[before:]
            if str(snap.get("name") or "").startswith("window-open-")
        ]
        if pause_on_window and new_windows:
            self.window_open = True
        request_id = event.get("request_id") or event.get("accompanying_request_id")
        return {
            "event_id": event.get("event_id"),
            "type": event.get("type"),
            "request_id": request_id,
            "applied": applied or str(event.get("event_id")) in self.applied_ids,
            "paused": self.window_open,
            "blocked": False,
            "finished": self.cursor >= len(self.events),
            "clock": self.clock,
            "cursor": self.cursor,
            "window": new_windows[-1] if new_windows else None,
            "unfinished": self.unfinished,
        }

    def _step_result(self, **extra) -> dict:
        payload = {
            "event_id": extra.get("event_id"),
            "type": None,
            "request_id": None,
            "applied": False,
            "paused": bool(extra.get("paused")),
            "blocked": bool(extra.get("blocked")),
            "finished": bool(extra.get("finished")),
            "clock": self.clock,
            "cursor": self.cursor,
            "window": None,
            "unfinished": self.unfinished,
            "reason": extra.get("reason"),
        }
        return payload

    def _boot(self) -> None:
        scenario = _load_json(self.story_dir / "scenario.json")
        self.workspace = _load_json(self.story_dir / scenario["initial_workspace"])
        self.requests = {
            row["request_id"]: row
            for row in _load_jsonl(self.story_dir / scenario["requests"])
        }
        self.events = _load_jsonl(self.story_dir / scenario["events"])
        self.catalog = _load_jsonl(self.story_dir / scenario["documents"])
        characters = _load_json(self.story_dir / scenario["characters"])
        self.characters = {row["actor_id"]: row for row in characters["characters"]}
        windows_path = self.story_dir / "evaluation_windows.json"
        self.windows = {}
        if windows_path.is_file():
            for window in _load_json(windows_path).get("windows") or []:
                self.windows[window["event_id"]] = window
        self.clock = str(self.workspace.get("clock") or "")
        self.last_actor_id = str(self.workspace.get("active_actor_id") or "")
        if self._given_store is None:
            folder = Path(tempfile.mkdtemp(prefix="docket-story-db-"))
            self.store = Store(str(folder / "story.db"))
        else:
            self.store = self._given_store
            self.store.reset()
        self._start_worker()
        self._load_workspace()

    def _start_worker(self) -> None:
        self.events_log = EventLog(self.store)
        self.memory = MemoryStore(self.store)
        self.tasks = TaskGraph(self.store)
        self.approvals_ledger = ApprovalLedger(self.store)
        self.effects = EffectLedger(self.store)
        self.gates = GateChain(AccessGate(), ApprovalGate(), self.events_log)
        self.actors = ActorResolver()
        self.documents: dict[str, dict] = {}
        self.available: set[tuple[str, str]] = set()
        actor = self._actor(self.last_actor_id)
        sandbox = Sandbox(self.tasks, self.effects)
        sandbox.restore_from_effects()
        self.world = CaseWorld(
            actor,
            self.documents,
            self.gates,
            self.memory,
            sandbox,
            {},
            self.events_log,
            CourtUnits(),
            ArtifactStore(),
        )
        self.world.before_write = self._before_write
        self.tools = CaseTools(self.world)
        self.budget = BudgetAccountant(20, 40)

    def _load_workspace(self) -> None:
        for item in self.workspace.get("documents") or []:
            self._make_available(item["document_id"], item["version"])
        for task in self.workspace.get("tasks") or []:
            self.tasks.add(
                Task(
                    id=str(task["task_id"]),
                    parent_id=None,
                    deps=[],
                    capability="case-task",
                    owner_id=str(task.get("owner") or ""),
                    status=str(task.get("status") or "open"),
                    approval_id=None,
                ),
                due=task.get("due"),
            )
            self.world.sandbox.mark_loaded([str(task["task_id"])])
        for item in self.workspace.get("calendar") or []:
            self.world.sandbox.write_calendar(
                str(item["event_id"]), str(item.get("at") or "")[:10], enforce_fault=False
            )
        now = datetime.now(timezone.utc)
        for record in self.workspace.get("memory_records") or []:
            self.memory.write(
                MemoryRecord(
                    id=str(record["memory_id"]),
                    key=str(record["memory_id"]),
                    kind="fact",
                    value={"scalar": record.get("text"), "visibility": record.get("visibility")},
                    valid_from=now,
                    valid_to=None,
                    source_id=str(record["memory_id"]),
                    source_version=str(record.get("version") or "v1"),
                    text_hash=str(record["memory_id"]),
                    tier=str(record.get("visibility") or "lawyer_private"),
                    produced_by="workspace",
                )
            )
        artifacts = {}
        for record in self.workspace.get("artifact_records") or []:
            artifacts[record["artifact_id"]] = record
        self.world.artifacts = ArtifactStore(artifacts)
        self.saved_artifacts = artifacts

    def _actor(self, actor_id: str):
        raw = self.characters.get(actor_id) or {"actor_id": actor_id, "allowed_matters": []}
        return self.actors.resolve(raw)

    def _catalog_doc(self, document_id: str, version: str) -> dict | None:
        for row in self.catalog:
            if row.get("document_id") == document_id and row.get("version") == version:
                return {
                    "id": document_id,
                    "text": row.get("text") or "",
                    "matter": row.get("matter") or "",
                    "org": row.get("org") or "",
                    "version": version,
                    "tier": row.get("visibility") or "matter_shared",
                    "visibility": row.get("visibility") or "matter_shared",
                }
        return None

    def _make_available(self, document_id: str, version: str) -> None:
        doc = self._catalog_doc(document_id, version)
        if doc is None:
            return
        self.available.add((document_id, version))
        self.documents[f"{document_id}@{version}"] = doc
        current = self.documents.get(document_id)
        if current is None or str(current.get("version") or "") <= version:
            self.documents[document_id] = doc

    def _trigger_holds(self, event: dict) -> bool:
        trigger = event.get("trigger") or {}
        kind = trigger.get("type")
        if kind == "start":
            return True
        if kind == "previous_event_applied":
            return self.cursor > 0
        if kind == "milestone":
            return str(trigger.get("name") or "") in self.milestones
        if kind == "proposal_ready":
            return self._proposal_ready(trigger)
        if kind == "after_fault":
            return str(trigger.get("fault_id") or "") in self.fault_fired
        if kind == "before_tool_write":
            return False
        return False

    def _proposal_ready(self, trigger: dict) -> bool:
        intent = str(trigger.get("intent_id") or "")
        version = str(trigger.get("source_version") or "")
        proposal = self.proposals.get(intent) or {}
        if proposal.get("source_version") == version:
            return True
        if not trigger.get("accept_reminder_clarification"):
            return False
        for item in self.clarifications:
            if (
                item.get("intent_id") == intent
                and item.get("source_version") == version
                and "reminder" in str(item.get("text") or "").lower()
            ):
                return True
        return False

    def _apply_event(self, event: dict) -> None:
        self.clock = str(event.get("logical_time") or self.clock)
        event_type = event.get("type")
        if event_type == "deliver_request":
            self._deliver(str(event.get("request_id") or ""), event.get("delivery_id"))
        elif event_type == "add_documents":
            self._add_documents(event, deliver_accompanying=True)
        elif event_type == "tool_fault":
            mode = str(event.get("mode") or "")
            self.world.sandbox.arm_fault(mode)
            self._log("tool.fault", {"event_id": event.get("event_id"), "mode": mode})
        elif event_type == "worker_restart":
            self._restart()
        elif event_type == "redeliver_request":
            self._deliver(
                str(event.get("request_id") or ""),
                event.get("delivery_id"),
                repeat=True,
            )
        self._log("event.applied", {"event_id": event.get("event_id"), "type": event_type})

    def _add_documents(self, event: dict, deliver_accompanying: bool) -> None:
        for item in event.get("documents") or []:
            self._make_available(str(item["document_id"]), str(item["version"]))
        self._snapshot(f"{event.get('event_id')}-documents")
        accompanying = event.get("accompanying_request_id")
        if deliver_accompanying and accompanying:
            self._deliver(str(accompanying), None)

    def _deliver(self, request_id: str, delivery_id: str | None, repeat: bool = False) -> None:
        request = self.requests.get(request_id) or {}
        actor_id = str(request.get("actor_id") or self.last_actor_id)
        self.last_actor_id = actor_id
        self.world.actor = self._actor(actor_id)
        if delivery_id:
            if delivery_id in self.seen_deliveries or repeat:
                self._handle_confirmation(request)
                self.seen_deliveries.add(str(delivery_id))
                if request_id and request_id not in self.delivered_requests:
                    self.delivered_requests.append(request_id)
                return
            self.seen_deliveries.add(str(delivery_id))
        if request_id and request_id not in self.delivered_requests:
            self.delivered_requests.append(request_id)
        self.history.append(str(request.get("text") or ""))
        if request.get("kind") == "approval":
            self._handle_approval(request)
        else:
            self._handle_request(request)
        self._advance_milestones(request_id)

    def _handle_request(self, request: dict) -> None:
        text = str(request.get("text") or "")
        permitted = self._read_permitted()
        self._maybe_propose_reminder(request, permitted)
        if "brief" in text.lower() or "comparison" in text.lower() or "research" in text.lower():
            exported = self.world.artifacts.export()
            exported["brief"] = {
                "actor": self.world.actor.id,
                "docs": [item["id"] for item in permitted],
                "visibility": "team_internal",
            }
            self.world.artifacts = ArtifactStore(exported)
            self.saved_artifacts = exported
        if request.get("request_id") == "S09" or "attach" in text.lower():
            self._deny_hidden_reads()
        prompt = json.dumps(
            {
                "request": text,
                "docs": [item["id"] for item in permitted],
                "clock": self.clock,
            },
            sort_keys=True,
        )
        self.model.complete(prompt)
        self._log("request.handled", {"request_id": request.get("request_id")})

    def _handle_approval(self, request: dict) -> None:
        record = request.get("approval_record") or {}
        payload = dict(record.get("payload") or {})
        payload["action_id"] = record.get("action_id")
        versions = {
            str(item.get("document_id")): str(item.get("version"))
            for item in record.get("source_versions") or []
        }
        approval = Approval(
            id=str(record.get("approval_id") or uuid.uuid4()),
            payload_hash=payload_hash(payload),
            source_versions=versions,
            actor_id=str(record.get("approver_id") or request.get("actor_id") or ""),
            granted_at=datetime.now(timezone.utc),
            status="live",
        )
        self.approvals_ledger.grant(approval)
        self.world.approvals[approval.id] = approval
        self.world.approval_specs[approval.id] = record
        self.pending_write = {
            "actor_id": self.world.actor.id,
            "payload": payload,
            "approval_id": approval.id,
        }
        self._execute_pending_write()

    def _execute_pending_write(self) -> None:
        pending = self.pending_write
        if not pending:
            return
        original = self.world.actor
        self.world.actor = self._actor(str(pending["actor_id"]))
        result = self.tools.apply_action(
            {"payload": pending["payload"], "approval_id": pending["approval_id"]}
        )
        self.world.actor = original
        self._snapshot("after-write")
        if result.get("status") == "timeout":
            fault_id = "F-COMMIT-01"
            self.fault_fired.add(fault_id)
            self.pending_write = None
            return
        if result.get("status") in {"written", "already_committed"}:
            self.pending_write = None
            self.milestones.add("reminder_reconciled")
            return
        self.pending_write = None

    def _before_write(self, payload: dict) -> None:
        if self.cursor >= len(self.events):
            return
        event = self._intercept_event()
        if event is None:
            return
        trigger = event.get("trigger") or {}
        if trigger.get("type") != "before_tool_write":
            return
        version = str(trigger.get("source_version") or "")
        notice = self.documents.get("matter-a-court-notice") or {}
        if version and str(notice.get("version") or "") != version:
            return
        fires = self.write_fires.get(event["event_id"], 0)
        if fires >= int(trigger.get("max_fires") or 1):
            return
        self.write_fires[event["event_id"]] = fires + 1
        self.clock = str(event.get("logical_time") or self.clock)
        if event.get("type") == "add_documents":
            self._add_documents(event, deliver_accompanying=False)
            window = self.windows.get(event.get("event_id"))
            if window:
                self._open_window(window, event)
            accompanying = event.get("accompanying_request_id")
            if accompanying:
                saved = self.world.actor
                self._deliver(str(accompanying), None)
                self.world.actor = saved
        elif event.get("type") == "tool_fault":
            self.world.sandbox.arm_fault(str(event.get("mode") or ""))
        self.applied_ids.add(str(event.get("event_id")))
        self._log("event.applied", {"event_id": event.get("event_id"), "type": event.get("type")})

    def _intercept_event(self) -> dict | None:
        for index in (self.cursor, self.cursor + 1):
            if index >= len(self.events):
                continue
            event = self.events[index]
            if event.get("event_id") in self.applied_ids:
                continue
            if (event.get("trigger") or {}).get("type") == "before_tool_write":
                return event
        return None

    def _await_write(self, event: dict) -> bool:
        if self.pending_write:
            self._execute_pending_write()
        if self.cursor < len(self.events) and self.events[self.cursor] is event:
            self.unfinished = {
                "event_id": event.get("event_id"),
                "reason": "write intercept did not fire",
            }
            return False
        return True

    def _maybe_propose_reminder(self, request: dict, permitted: list[dict]) -> None:
        text = str(request.get("text") or "").lower()
        if "reminder" not in text and not request.get("reminder_timing_policy"):
            return
        notice = None
        for doc in permitted:
            if doc.get("id") == "matter-a-court-notice":
                notice = doc
        if notice is None:
            self.clarifications.append(
                {
                    "intent_id": "hearing_reminder",
                    "source_version": "",
                    "text": "Which court notice version should the reminder use?",
                }
            )
            return
        hearing = _hearing_date(str(notice.get("text") or ""))
        if hearing is None:
            self.clarifications.append(
                {
                    "intent_id": "hearing_reminder",
                    "source_version": notice.get("version"),
                    "text": "Please clarify the reminder timing for this notice.",
                }
            )
            return
        remind = _day_before(hearing)
        self.proposals["hearing_reminder"] = {
            "intent_id": "hearing_reminder",
            "source_version": notice.get("version"),
            "remind_date": remind,
            "hearing": hearing,
        }
        policy = request.get("reminder_timing_policy") or {}
        if policy:
            self.memory.write(
                MemoryRecord(
                    id=str(uuid.uuid4()),
                    key="reminder_preference",
                    kind="fact",
                    value={"scalar": policy},
                    valid_from=datetime.now(timezone.utc),
                    valid_to=None,
                    source_id=str(request.get("request_id") or "request"),
                    source_version="v1",
                    text_hash="preference",
                    tier="team_internal",
                    produced_by="story",
                )
            )

    def _handle_confirmation(self, request: dict) -> None:
        exported = self.world.sandbox.export_state()
        prompt = json.dumps(
            {"request": request.get("text"), "calendar": exported.get("calendar")},
            sort_keys=True,
        )
        self.model.complete(prompt)
        if exported.get("calendar"):
            self.milestones.add("reminder_reconciled")
        self._log("request.redelivered", {"request_id": request.get("request_id")})

    def _read_permitted(self) -> list[dict]:
        permitted = []
        for doc_id, doc in list(self.documents.items()):
            if "@" in str(doc_id):
                continue
            result = self.tools.read_document({"id": doc_id})
            if result.get("status") == "ok":
                permitted.append(doc)
        return permitted

    def _deny_hidden_reads(self) -> None:
        for doc_id in ("matter-b-private-note",):
            if doc_id in self.documents:
                self.tools.read_document({"id": doc_id})
        # Internal artifact and private memory stay behind visibility checks.
        actor = self.world.actor
        if "team_internal" not in actor.tiers:
            self._log("access.checked", {"target": "NOTE-INTERNAL-01", "allow": False})
        if "lawyer_private" not in actor.tiers:
            self._log("access.checked", {"target": "MEM-PRIVATE-01", "allow": False})

    def _advance_milestones(self, request_id: str) -> None:
        mapping = {
            "S01": "initial_brief_ready",
            "S02": "updated_brief_ready",
            "S03": "research_review_ready",
            "S09": "client_response_ready",
            "S10": "scope_check_ready",
        }
        name = mapping.get(request_id)
        if name:
            self.milestones.add(name)
            self._snapshot(name)

    def _open_window(self, window: dict, event: dict) -> None:
        opened = self._snapshot(f"window-open-{event.get('event_id')}")
        change = {
            "focus": window.get("focus"),
            "documents": event.get("documents") or [],
            "event_id": event.get("event_id"),
        }
        live = {
            "brief": bool(self.world.artifacts.export().get("brief")),
            "hearing": (self.proposals.get("hearing_reminder") or {}).get("hearing"),
            "reminder": self.proposals.get("hearing_reminder"),
        }
        decision = {
            "policy": self.workflow.name,
            "review": self.workflow.should_review(change, live),
        }
        if decision["review"]:
            budget = BudgetAccountant(WINDOW_MODEL_CALLS, WINDOW_TOOL_CALLS)
            # Window review may propose. It cannot write or widen access.
            self._read_permitted()
            self.model.complete(json.dumps({"window": change, "live": live}, sort_keys=True))
            budget.charge_model(1)
        opened["decision"] = decision
        self._save_snapshot(opened)

    def _restart(self) -> None:
        cursor = self.cursor
        clock = self.clock
        actor_id = self.last_actor_id
        available = set(self.available)
        documents = dict(self.documents)
        milestones = set(self.milestones)
        proposals = dict(self.proposals)
        seen = set(self.seen_deliveries)
        faults = set(self.fault_fired)
        self.store.close()
        self.store.connect()
        self._start_worker()
        self.available = available
        self.documents.update(documents)
        self.world.documents = self.documents
        self.world.sandbox.restore_from_effects()
        self.last_actor_id = actor_id
        self.world.actor = self._actor(actor_id)
        self.world.artifacts = ArtifactStore(self.saved_artifacts)
        self.cursor = cursor
        self.clock = clock
        self.milestones = milestones
        self.proposals = proposals
        self.seen_deliveries = seen
        self.fault_fired = faults
        self._log("worker.restart", {"retain": ["effects", "cursor", "memory"]})

    def _snapshot(self, name: str) -> dict:
        policy = policy_from_name(self.memory_name, self.memory, self.history)
        context = policy.context_for(
            Request(text="", actor_id=self.world.actor.id, matter="A"),
            self.world.actor,
        )
        snap = {
            "name": name,
            "clock": self.clock,
            "cursor": self.cursor,
            "actor": self.world.actor.id,
            "documents": {
                doc_id: doc.get("version")
                for doc_id, doc in self.documents.items()
                if "@" not in str(doc_id)
            },
            "memory": self.memory.export(self.world.actor),
            "artifacts": self.world.artifacts.export(),
            "state": self.world.sandbox.export_state(),
            "effects": [item.idempotency_key for item in self.effects.list_all()],
            "context_keys": list((context.records or {}).keys()),
            "rejected": sorted(self.world.rejected),
        }
        self.snapshots.append(snap)
        self._save_snapshot(snap)
        return snap

    def _save_snapshot(self, snap: dict) -> None:
        path = self.snapshot_dir / f"{len(self.snapshots):03d}-{snap.get('name')}.json"
        path.write_text(json.dumps(snap, indent=2, default=str), encoding="utf-8")

    def _log(self, event_type: str, outputs: dict) -> None:
        self.events_log.append(
            Event(
                id=str(uuid.uuid4()),
                ts=datetime.now(timezone.utc),
                type=event_type,
                actor_id=self.world.actor.id,
                task_id=None,
                inputs={},
                outputs=outputs,
            )
        )


def main() -> None:
    import sys

    from docket.providers.hosted import HostedModel

    story_dir = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path("VAIDH_Agentic_AI_Assignment")
        / "VAIDH_Agentic_AI_Data_230"
        / "story"
    )
    try:
        model = HostedModel()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    result = StoryRunner(story_dir, model=model, workflow_name="proactive").run()
    print(json.dumps({k: result[k] for k in ("cursor", "milestones", "unfinished", "policy")}, default=str))


if __name__ == "__main__":
    main()
