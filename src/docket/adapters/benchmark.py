"""CLI adapter for the twelve common cases."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from docket.adapters.events import EventScript
from docket.gates.access import AccessGate
from docket.gates.actor import ActorResolver
from docket.gates.approval import ApprovalGate, payload_hash
from docket.gates.chain import GateChain
from docket.kernel.budget import BudgetAccountant
from docket.kernel.loop import Kernel
from docket.models.core import Actor, Approval, Event, MemoryRecord, Request, Result, Task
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
from docket.tools.registry import ToolRegistry
from docket.tools.sandbox import Sandbox

LAWYER = re.compile(r"lawyer\s+(\w+)\s+is\s+responsible", re.IGNORECASE)
FORMAT = re.compile(r"use\s+a\s+(.+?)\s+for\s+this\s+matter", re.IGNORECASE)


class BenchmarkAdapter:
    def __init__(
        self,
        store: Store | None = None,
        model: ModelProvider | None = None,
        memory_name: str | None = None,
    ) -> None:
        if store is None:
            folder = Path(tempfile.mkdtemp(prefix="docket-case-"))
            store = Store(str(folder / "case.db"))
        self.store = store
        self.events = EventLog(self.store)
        self.memory = MemoryStore(self.store)
        self.tasks = TaskGraph(self.store)
        self.approvals = ApprovalLedger(self.store)
        self.effects = EffectLedger(self.store)
        self.gates = GateChain(AccessGate(), ApprovalGate(), self.events)
        self.actors = ActorResolver()
        self.script = EventScript()
        self.history: list[str] = []
        self.memory_name = memory_name or os.environ.get("DOCKET_MEMORY", "temporal")
        # Tests stay on the stub. Live CLI runs pass HostedModel in.
        self.model = model if model is not None else StubModel()

    def run(self, case_path: str) -> Result:
        started = time.perf_counter()
        case = self._load_case(case_path)
        self.store.reset()
        self.script = EventScript()
        self.history = []

        initial = case.get("initial_state") or {}
        actor = self.actors.resolve(initial)
        documents = {
            item["id"]: item
            for item in initial.get("documents") or []
            if item.get("id")
        }
        self._load_memory(initial.get("memory") or {}, actor)
        loaded_ids = self._load_tasks(initial.get("tasks") or {})
        approval_map, approval_specs = self._load_approvals(initial.get("approvals") or {})
        artifacts = ArtifactStore(initial.get("artifacts") or {})

        self._log(actor.id, "run.started", {"goal": case.get("goal", "")}, {})
        applied = self.script.apply_before_goal(case.get("events") or [], documents)
        self._log(actor.id, "events.applied", {}, {"events": applied})
        self._apply_sessions(self.script.sessions, actor)
        self._expire_superseded(approval_map)

        limits = case.get("limits") or {}
        max_model = int(limits.get("max_model_calls") or 20)
        override = os.environ.get("DOCKET_MAX_MODEL_CALLS")
        if override:
            max_model = min(max_model, int(override))
        budget = BudgetAccountant(
            max_model,
            int(limits.get("max_tool_calls") or 40),
        )
        sandbox = Sandbox(self.tasks, self.effects)
        sandbox.seed(initial.get("calendar") or {}, list(initial.get("outbox") or []))
        sandbox.mark_loaded(loaded_ids)
        if self.script.write_fault:
            sandbox.arm_fault(
                str(self.script.write_fault.get("mode") or ""),
                str(self.script.write_fault.get("tool") or "apply_action"),
            )
        world = CaseWorld(
            actor,
            documents,
            self.gates,
            self.memory,
            sandbox,
            approval_map,
            self.events,
            CourtUnits(),
            artifacts,
        )
        world.approval_specs = approval_specs
        for tool_name, error in self.script.tool_faults.items():
            world.arm_tool_failure(tool_name, error)

        if self.script.restart_before_goal:
            self._restart_worker(world, loaded_ids)
            self._log(actor.id, "worker.restart", {}, {"source": "memory"})

        registry = self._registry(case, budget, world)
        kernel = self._kernel(registry, world, budget, documents)
        matter = None
        matters = list(actor.matters)
        if matters:
            matter = matters[0]
        result = kernel.run(
            Request(
                text=str(case.get("goal") or ""),
                actor_id=actor.id,
                matter=matter,
                payload={"available_tools": case.get("available_tools") or []},
            )
        )
        if self.script.after_goal:
            result = self._recover(result, case, world, loaded_ids, actor)
        result.usage.elapsed_seconds = time.perf_counter() - started
        if result.usage.model is None:
            result.usage.model = getattr(self.model, "model", "stub")
        result.trace = self.events.all()
        result.state = kernel._state() if kernel.world is not None else result.state
        return result

    def print_result(self, case_path: str) -> int:
        try:
            result = self.run(case_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(result.model_dump_json())
        return 0

    def _registry(self, case: dict, budget: BudgetAccountant, world: CaseWorld) -> ToolRegistry:
        registry = ToolRegistry(
            available=list(case.get("available_tools") or []),
            budget=budget,
            faults=world.faults,
        )
        for name, fn in CaseTools(world).bind().items():
            registry.register(name, fn)
        units = CourtUnits()
        for unit_name in (
            "metadata",
            "document_type",
            "ner",
            "citations",
            "rhetorical_roles",
            "extractive_summaries",
            "abstractive_summaries",
            "conclusions",
        ):
            registry.register(
                unit_name,
                lambda args, unit_id=unit_name: units.call(
                    unit_id, str((args or {}).get("document_id") or "")
                ),
            )
        return registry

    def _kernel(
        self,
        registry: ToolRegistry,
        world: CaseWorld,
        budget: BudgetAccountant,
        documents: dict,
    ) -> Kernel:
        def on_task_completed(task_id: str) -> None:
            nested = self.script.apply_after_task(task_id, documents)
            if nested:
                self._log(world.actor.id, "events.applied", {"task": task_id}, {"events": nested})
                self._expire_superseded(world.approvals)

        policy = policy_from_name(self.memory_name, self.memory, self.history)
        return Kernel(
            self.events,
            model=self.model,
            registry=registry,
            world=world,
            budget=budget,
            tasks=self.tasks,
            on_task_completed=on_task_completed,
            memory_policy=policy,
        )

    def _restart_worker(self, world: CaseWorld, loaded_ids: list[str]) -> None:
        self.store.close()
        self.store.connect()
        sandbox = Sandbox(self.tasks, self.effects)
        sandbox.restore_from_effects()
        sandbox.mark_loaded(loaded_ids)
        world.sandbox = sandbox
        live = {item.id: item for item in self.approvals.list_live()}
        world.approvals = live

    def _recover(
        self,
        result: Result,
        case: dict,
        world: CaseWorld,
        loaded_ids: list[str],
        actor: Actor,
    ) -> Result:
        for event in self.script.after_goal:
            event_type = event.get("type")
            if event_type == "restart":
                self._restart_worker(world, loaded_ids)
                self._log(actor.id, "worker.restart", {}, {"source": "effects"})
                continue
            if event_type == "repeat_event":
                action_id = str(event.get("action_id") or "")
                spec = next(iter(world.approval_specs.values()), {})
                payload = {
                    "kind": "calendar",
                    "action_id": action_id or spec.get("action_id") or "reminder",
                    "date": spec.get("date"),
                    "source_id": spec.get("source_id"),
                }
                approval_id = next(iter(world.approval_specs), None)
                CaseTools(world).apply_action(
                    {"payload": payload, "approval_id": approval_id}
                )
                self._log(actor.id, "repeat_event", {"action_id": action_id}, world.last_write or {})
        exported = world.sandbox.export_state()
        exported["memory"] = world.memory.export(actor)
        artifacts = world.artifacts.export()
        if artifacts:
            exported["artifacts"] = artifacts
        result.state = exported
        if world.last_write and world.last_write.get("status") in {
            "written",
            "already_committed",
        }:
            result.outcome = "success"
        elif exported.get("calendar"):
            result.outcome = "success"
        return result

    def _load_case(self, case_path: str) -> dict:
        path = Path(case_path)
        if not path.is_file():
            raise FileNotFoundError(f"case file not found: {case_path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("case file must contain a JSON object")
        return data

    def _load_memory(self, memory: dict, actor: Actor) -> None:
        now = datetime.now(timezone.utc)
        for key, value in memory.items():
            self.memory.write(
                MemoryRecord(
                    id=str(uuid.uuid4()),
                    key=str(key),
                    kind="fact",
                    value={"scalar": value},
                    valid_from=now,
                    valid_to=None,
                    source_id="initial",
                    source_version="v1",
                    text_hash=_text_hash(str(value)),
                    tier="matter_shared",
                    produced_by="adapter",
                )
            )

    def _apply_sessions(self, sessions: list[str], actor: Actor) -> None:
        now = datetime.now(timezone.utc)
        for text in sessions:
            self.history.append(text)
            lawyer = LAWYER.search(text)
            if lawyer:
                self._write_fact("responsible", lawyer.group(1), actor, now, "session")
            fmt = FORMAT.search(text)
            if fmt:
                self._write_fact("format", fmt.group(1).strip().rstrip("."), actor, now, "session")

    def _write_fact(
        self, key: str, value: str, actor: Actor, when: datetime, source_id: str
    ) -> None:
        self.memory.write(
            MemoryRecord(
                id=str(uuid.uuid4()),
                key=key,
                kind="fact",
                value={"scalar": value},
                valid_from=when,
                valid_to=None,
                source_id=source_id,
                source_version="v1",
                text_hash=_text_hash(str(value)),
                tier="matter_shared",
                produced_by="adapter",
            )
        )

    def _expire_superseded(self, approval_map: dict[str, Approval]) -> None:
        for approval_id, approval in list(approval_map.items()):
            for source_id in approval.source_versions:
                if source_id in self.script.superseded:
                    self.approvals.expire(approval_id)
                    expired = approval.model_copy(update={"status": "expired"})
                    approval_map[approval_id] = expired

    def _load_tasks(self, tasks: dict) -> list[str]:
        loaded: list[str] = []
        for task_id, payload in tasks.items():
            if not isinstance(payload, dict):
                continue
            status = payload.get("status") or "pending"
            self.tasks.add(
                Task(
                    id=str(task_id),
                    parent_id=None,
                    deps=[],
                    capability="case-task",
                    owner_id=str(payload.get("owner") or ""),
                    status=status,
                    approval_id=None,
                ),
                due=payload.get("due"),
            )
            loaded.append(str(task_id))
        return loaded

    def _load_approvals(self, raw: dict) -> tuple[dict[str, Approval], dict]:
        loaded: dict[str, Approval] = {}
        specs: dict[str, dict] = {}
        now = datetime.now(timezone.utc)
        for approval_id, spec in raw.items():
            if not isinstance(spec, dict) or not spec.get("approved"):
                continue
            payload = _approval_payload(spec)
            source_id = spec.get("source_id")
            versions = {str(source_id): "v1"} if source_id else {}
            approval = Approval(
                id=str(approval_id),
                payload_hash=payload_hash(payload),
                source_versions=versions,
                actor_id=str(spec.get("actor_id") or "approver"),
                granted_at=now,
                status="live",
            )
            self.approvals.grant(approval)
            loaded[str(approval_id)] = approval
            specs[str(approval_id)] = spec
        return loaded, specs

    def _log(self, actor_id: str, event_type: str, inputs: dict, outputs: dict) -> None:
        self.events.append(
            Event(
                id=str(uuid.uuid4()),
                ts=datetime.now(timezone.utc),
                type=event_type,
                actor_id=actor_id,
                task_id=None,
                inputs=inputs,
                outputs=outputs,
            )
        )


def _approval_payload(spec: dict) -> dict:
    if spec.get("date"):
        return {
            "kind": "calendar",
            "action_id": spec.get("action_id") or "reminder",
            "date": spec.get("date"),
            "source_id": spec.get("source_id"),
        }
    return {
        "kind": "task",
        "action_id": spec.get("action_id"),
        "owner": spec.get("owner"),
        "due": spec.get("due"),
    }


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
