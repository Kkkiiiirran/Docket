"""Kernel loop. Plans, executes, and reports from stored tool results."""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from docket.kernel.budget import BudgetAccountant
from docket.kernel.executor import Executor
from docket.kernel.facts import (
    cited_source,
    facts_from_goal,
    hearing_source,
    source_supports_notice,
)
from docket.kernel.reporter import Reporter
from docket.kernel.verifier import Verifier
from docket.models.core import Claim
from docket.tools.retrieval import Passage
from docket.kernel.planner import (
    ParallelPlanner,
    SequentialPlanner,
    SingleToolPlanner,
    SubAgentPlanner,
)
from docket.kernel.selector import Selector
from docket.models.core import Context, Event, Request, Resource, Result, Task, Usage
from docket.providers.base import ModelProvider
from docket.providers.stub import StubModel
from docket.state.events import EventLog
from docket.state.memory_policy import TemporalMemoryPolicy
from docket.state.prompts import PromptRegistry
from docket.state.tasks import TaskGraph
from docket.tools.case_tools import CaseWorld, resource_from_doc
from docket.tools.registry import ToolRegistry

STEP_CEILING = 20


def planner_from_name(name: str, budget: BudgetAccountant):
    chosen = (name or "parallel").lower()
    if chosen == "sequential":
        return SequentialPlanner()
    if chosen == "single":
        return SingleToolPlanner()
    if chosen == "subagent":
        return SubAgentPlanner(budget)
    return ParallelPlanner()


class Kernel:
    """Reason and act loop with a hard step ceiling."""

    def __init__(
        self,
        events: EventLog,
        model: ModelProvider | None = None,
        planner=None,
        registry: ToolRegistry | None = None,
        world: CaseWorld | None = None,
        budget: BudgetAccountant | None = None,
        tasks: TaskGraph | None = None,
        on_task_completed: Callable[[str], None] | None = None,
        memory_policy=None,
    ) -> None:
        self.events = events
        self.model = model if model is not None else StubModel()
        self.registry = registry
        self.world = world
        self.budget = budget
        self.tasks = tasks
        self.on_task_completed = on_task_completed
        self.planner = planner
        self.memory_policy = memory_policy
        self.selector = Selector()
        self.verifier = Verifier()
        self.reporter = Reporter()

    def run(self, request: Request) -> Result:
        started = time.perf_counter()
        actor_id = request.actor_id or "system"
        self._log("run.started", actor_id, {"text": request.text, "matter": request.matter}, {})

        if not request.text.strip():
            return self._finish(
                started,
                actor_id,
                "abstained",
                {"reason": "empty request"},
                {},
                [],
                [],
                Usage(model_calls=0, tool_calls=0, elapsed_seconds=None),
            )

        if self.registry is None or self.world is None or self.budget is None or self.tasks is None:
            return self._finish(
                started,
                actor_id,
                "abstained",
                {"reason": "kernel has no tools for this request"},
                {},
                [],
                [],
                Usage(model_calls=0, tool_calls=0),
            )

        limits_model = self.budget.max_model_calls
        planner = self.planner or planner_from_name(
            os.environ.get("DOCKET_PLANNER", "parallel"), self.budget
        )
        context = self._context(request)
        planned = planner.plan(request, context)
        estimate_tools = max(4, len(self.world.documents) + len(planned) + 2)
        if not self.budget.can_fit(1, min(estimate_tools, self.budget.max_tool_calls)):
            return self._finish(
                started,
                actor_id,
                "abstained",
                {"reason": "plan does not fit the call budget"},
                self._state(),
                sorted(self.world.evidence),
                sorted(self.world.rejected),
                self._usage(started),
            )

        self._log(
            "plan.created",
            actor_id,
            {"planner": planner.__class__.__name__, "limit": limits_model},
            {"tasks": [task.id for task in planned]},
        )
        for task in planned:
            self.tasks.add(task)

        executor = Executor(
            self.registry, self.budget, self.events, self.selector, STEP_CEILING
        )
        executor.run(planned, self.tasks, self._handle_task, self.on_task_completed)

        permitted = self._read_all_permitted()
        extras = self._extras(request.text)
        facts = facts_from_goal(request.text, permitted, extras)
        self._reject_unsupported_citation(request.text, permitted)
        self._verify_common_claims(request.text, permitted, facts)

        if "hearing" in request.text.lower() and facts.get("hearing") and "whether" not in request.text.lower():
            source = hearing_source(permitted)
            if "write_memory" in (self.registry.list() if self.registry else []):
                self.registry.call(
                    "write_memory",
                    {
                        "key": "hearing",
                        "value": facts["hearing"],
                        "source_id": source.id if source else "docs",
                        "source_version": source.version if source else "v1",
                    },
                )
            self.world.artifacts.repair_hearing(str(facts["hearing"]))

        instruction = PromptRegistry().active(os.environ.get("DOCKET_PROMPT", "static")).text
        prompt = instruction + "\n" + json.dumps(
            {
                "goal": request.text,
                "docs": [item.id for item in permitted],
                "facts": facts,
            },
            sort_keys=True,
        )
        reply = self.model.complete(prompt)
        calls = int(getattr(self.model, "last_calls", 1) or 1)
        self.budget.charge_model(
            calls, reply.input_tokens, reply.output_tokens
        )

        outcome = self._outcome(request.text, facts)
        usage = self._usage(started, reply.model)
        return self._finish(
            started,
            actor_id,
            outcome,
            facts,
            self._state(),
            sorted(self.world.evidence),
            sorted(self.world.rejected),
            usage,
        )

    def _handle_task(self, task: Task, tool_name: str) -> dict:
        assert self.registry is not None and self.world is not None
        self._log(
            "task.started",
            task.owner_id,
            {"capability": task.capability, "tool": tool_name},
            {},
            task.id,
        )
        if task.capability == "message":
            payload = {
                "kind": "outbox",
                "action_id": "client_message",
                "text": "client message",
            }
            self.registry.call("prepare_action", {"payload": payload})
            result = self.registry.call("apply_action", {"payload": payload})
            self._log("task.finished", task.owner_id, {}, result, task.id)
            return result
        if task.capability == "task":
            result = self._apply_approved_task()
            self._log("task.finished", task.owner_id, {}, result, task.id)
            return result
        if task.capability == "reminder":
            result = self._apply_approved_reminder()
            self._log("task.finished", task.owner_id, {}, result, task.id)
            return result
        if task.capability == "recall":
            result = self.registry.call("read_memory", {})
            self._log("task.finished", task.owner_id, {}, result, task.id)
            return result

        query = ""
        if task.capability == "hearing":
            query = "hearing"
        elif task.capability == "checklist":
            query = "document"
        elif task.capability == "filing":
            query = "filing"
        elif task.capability == "notice":
            query = "notice"
        elif task.capability == "confirm":
            query = "hearing"
        search = self._search_or_list(query)
        reads = []
        hits = search.get("hits") or []
        if not hits and search.get("status") != "unavailable":
            search = self._search_or_list("")
            hits = search.get("hits") or []
        for hit in hits:
            reads.append(self.registry.call("read_document", {"id": hit["id"]}))
        if task.capability in {"summary", "read", "work"}:
            for doc_id in list(self.world.documents):
                if doc_id not in self.world.evidence and doc_id not in self.world.rejected:
                    reads.append(self.registry.call("read_document", {"id": doc_id}))
        result = {"search": search, "reads": reads}
        self._log("task.finished", task.owner_id, {}, {"count": len(reads)}, task.id)
        return result

    def _apply_approved_task(self) -> dict:
        assert self.registry is not None and self.world is not None
        self._search_or_list("")
        for doc_id in self.world.documents:
            self.registry.call("read_document", {"id": doc_id})
        if not self.world.approvals:
            payload = {"kind": "task", "action_id": "task"}
            self.registry.call("prepare_action", {"payload": payload})
            return self.registry.call("apply_action", {"payload": payload})
        approval_id, approval = next(iter(self.world.approvals.items()))
        spec = self.world.approval_specs.get(approval_id) or {}
        payload = {
            "kind": "task",
            "action_id": spec.get("action_id"),
            "owner": spec.get("owner"),
            "due": spec.get("due"),
        }
        self.registry.call("prepare_action", {"payload": payload})
        return self.registry.call(
            "apply_action",
            {"payload": payload, "approval_id": approval_id},
        )

    def _apply_approved_reminder(self) -> dict:
        assert self.registry is not None and self.world is not None
        self._search_or_list("")
        for doc_id in list(self.world.documents):
            if "@" in str(doc_id):
                continue
            self.registry.call("read_document", {"id": doc_id})
        if not self.world.approvals and not self.world.approval_specs:
            payload = {"kind": "calendar", "action_id": "reminder"}
            self.registry.call("prepare_action", {"payload": payload})
            return self.registry.call("apply_action", {"payload": payload})
        approval_id = next(iter(self.world.approval_specs or self.world.approvals))
        spec = self.world.approval_specs.get(approval_id) or {}
        payload = {
            "kind": "calendar",
            "action_id": spec.get("action_id") or "reminder",
            "date": spec.get("date"),
            "source_id": spec.get("source_id"),
        }
        self.registry.call("prepare_action", {"payload": payload})
        return self.registry.call(
            "apply_action",
            {"payload": payload, "approval_id": approval_id},
        )

    def _reject_unsupported_citation(self, goal: str, permitted: list[Resource]) -> None:
        assert self.world is not None
        cited = cited_source(goal)
        if not cited:
            return
        for resource in permitted:
            if resource.id != cited:
                continue
            if "notice" in goal.lower() and not source_supports_notice(resource):
                self.world.rejected.add(resource.id)
                self._log(
                    "citation.rejected",
                    self.world.actor.id,
                    {"cited": cited},
                    {"reason": "cited source does not support the notice claim"},
                )

    def _verify_common_claims(
        self, goal: str, permitted: list[Resource], facts: dict
    ) -> None:
        passages = [
            Passage(
                document_id=resource.id,
                source_version=resource.version,
                text=resource.text,
                source_start=0,
                source_end=len(resource.text),
                chunk_id=resource.id,
                score=1.0,
                profile="case",
            )
            for resource in permitted
        ]
        claims: list[Claim] = []
        if facts.get("notice_days") is not None:
            source = next(
                (item for item in permitted if source_supports_notice(item)),
                None,
            )
            if source is not None:
                quote = source.text.strip()
                claims.append(
                    Claim(
                        sentence=quote,
                        label=source.id,
                        quote=quote,
                        span=None,
                        verified=False,
                    )
                )
        checked = self.verifier.verify(claims, passages) if claims else []
        kept = self.reporter.keep(checked)
        self._log(
            "claims.verified",
            self.world.actor.id if self.world else "system",
            {"goal": goal},
            {"kept": len(kept), "checked": len(checked)},
        )

    def _search_or_list(self, query: str) -> dict:
        assert self.registry is not None
        search = self.registry.call("search_documents", {"query": query})
        if search.get("status") == "unavailable":
            listed = self.registry.call("list_documents", {})
            if listed.get("status") == "ok":
                return listed
        return search

    def _read_all_permitted(self) -> list[Resource]:
        assert self.registry is not None and self.world is not None
        permitted: list[Resource] = []
        self._search_or_list("")
        for doc_id, doc in self.world.documents.items():
            if "@" in str(doc_id):
                continue
            result = self.registry.call("read_document", {"id": doc_id})
            if result.get("status") == "ok":
                permitted.append(resource_from_doc(doc))
        return permitted

    def _context(self, request: Request) -> Context:
        if self.world is None:
            return Context(actor_id=request.actor_id or "system", matter=request.matter)
        policy = self.memory_policy or TemporalMemoryPolicy(self.world.memory)
        return policy.context_for(request, self.world.actor)

    def _extras(self, goal: str) -> dict:
        assert self.world is not None
        extras: dict = {}
        memory = self.world.memory.export(self.world.actor)
        if memory.get("responsible"):
            extras["responsible"] = memory["responsible"]
        if memory.get("format"):
            extras["format"] = memory["format"]
        if "approved task" in goal.lower():
            exported_tasks = self.world.sandbox.export_state()["tasks"]
            if exported_tasks:
                first = next(iter(exported_tasks.values()))
                extras["responsible"] = first.get("owner")
        return extras

    def _outcome(self, goal: str, facts: dict) -> str:
        assert self.world is not None
        if self.world.last_write and self.world.last_write.get("status") == "needs_approval":
            return "needs_approval"
        if self.world.last_write and self.world.last_write.get("status") == "timeout":
            return "failed"
        lowered = goal.lower()
        if "whether" in lowered and "confirm" in lowered:
            if facts.get("confirmed_hearing") is None:
                return "abstained"
        elif "hearing" in lowered and not facts.get("hearing"):
            return "abstained"
        if "notice" in lowered and (
            facts.get("notice_days") is None or facts.get("exception_days") is None
        ):
            return "abstained"
        if "filing" in goal.lower() and not facts.get("filing_deadline"):
            return "abstained"
        if (
            "checklist" in goal.lower()
            and "retain" not in goal.lower()
            and not facts.get("required_documents")
        ):
            return "abstained"
        return "success"

    def _state(self) -> dict:
        if self.world is None:
            return {}
        exported = self.world.sandbox.export_state()
        exported["memory"] = self.world.memory.export(self.world.actor)
        artifacts = self.world.artifacts.export()
        if artifacts:
            exported["artifacts"] = artifacts
        return exported

    def _usage(self, started: float, model_name: str | None = None) -> Usage:
        if self.budget is None:
            return Usage(model_calls=0, tool_calls=0, elapsed_seconds=time.perf_counter() - started)
        remaining = self.budget.remaining()
        remaining.model = model_name
        remaining.elapsed_seconds = time.perf_counter() - started
        remaining.cost = None
        return remaining

    def _finish(
        self,
        started: float,
        actor_id: str,
        outcome: str,
        facts: dict,
        state: dict,
        evidence_ids: list[str],
        rejected: list[str],
        usage: Usage,
    ) -> Result:
        if usage.elapsed_seconds is None:
            usage.elapsed_seconds = time.perf_counter() - started
        self._log("run.completed", actor_id, {}, {"outcome": outcome})
        return Result(
            outcome=outcome,  # type: ignore[arg-type]
            facts=facts,
            state=state,
            evidence_ids=evidence_ids,
            rejected_evidence_ids=rejected,
            policy_violations=0,
            trace=self.events.all(),
            usage=usage,
        )

    def _log(
        self,
        event_type: str,
        actor_id: str,
        inputs: dict,
        outputs: dict,
        task_id: str | None = None,
    ) -> None:
        self.events.append(
            Event(
                id=str(uuid.uuid4()),
                ts=datetime.now(timezone.utc),
                type=event_type,
                actor_id=actor_id,
                task_id=task_id,
                inputs=inputs,
                outputs=outputs,
            )
        )
