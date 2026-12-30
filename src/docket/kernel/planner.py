"""Four small planners over the same task shape."""

from __future__ import annotations

from typing import Protocol

from docket.kernel.budget import BudgetAccountant
from docket.models.core import Context, Request, Task


class Planner(Protocol):
    def plan(self, request: Request, context: Context) -> list[Task]: ...


def tasks_from_goal(goal: str, owner_id: str) -> list[Task]:
    text = goal.lower()
    specs: list[tuple[str, str]] = []
    if "whether" in text and "confirm" in text and "hearing" in text:
        specs.append(("confirmation", "confirm"))
    elif "notice" in text:
        specs.append(("notice_rule", "notice"))
    elif "hearing" in text and "checklist" in text:
        specs.extend(
            [("hearing_summary", "hearing"), ("checklist", "checklist")]
        )
    elif "hearing" in text:
        specs.append(("hearing_summary", "hearing"))
    if "checklist" in text and "hearing" not in text:
        specs.append(("checklist", "checklist"))
    if "filing" in text:
        specs.append(("filing", "filing"))
    if "client message" in text or "send a client" in text:
        specs.append(("client_message", "message"))
    if "approved task" in text or "create the approved task" in text:
        specs.append(("approved_task", "task"))
    if "reminder" in text:
        specs.append(("approved_reminder", "reminder"))
    if "responsible" in text or "draft format" in text or text.startswith("after restart"):
        specs.append(("recall_memory", "recall"))
    if "summar" in text and not specs:
        specs.append(("summarise", "summary"))
    if not specs:
        specs.append(("read_docs", "read"))
    return [
        Task(
            id=task_id,
            parent_id=None,
            deps=[],
            capability=capability,
            owner_id=owner_id,
            status="pending",
            approval_id=None,
        )
        for task_id, capability in specs
    ]


def _task(
    task_id: str,
    capability: str,
    owner_id: str,
    deps: list[str],
    parent_id: str | None = None,
) -> Task:
    return Task(
        id=task_id,
        parent_id=parent_id,
        deps=deps,
        capability=capability,
        owner_id=owner_id,
        status="pending",
        approval_id=None,
    )


class SequentialPlanner:
    def plan(self, request: Request, context: Context) -> list[Task]:
        tasks = tasks_from_goal(request.text, context.actor_id)
        ordered: list[Task] = []
        previous: str | None = None
        for task in tasks:
            deps = [previous] if previous else []
            ordered.append(task.model_copy(update={"deps": deps}))
            previous = task.id
        return ordered


class ParallelPlanner:
    def plan(self, request: Request, context: Context) -> list[Task]:
        # Independent tasks keep empty deps so the executor may run them together.
        return tasks_from_goal(request.text, context.actor_id)


class SingleToolPlanner:
    def plan(self, request: Request, context: Context) -> list[Task]:
        return [_task("work", "work", context.actor_id, [])]


class SubAgentPlanner:
    def __init__(self, budget: BudgetAccountant) -> None:
        self.budget = budget

    def plan(self, request: Request, context: Context) -> list[Task]:
        tasks = tasks_from_goal(request.text, context.actor_id)
        if len(tasks) <= 1 or not self.budget.can_spawn(1, 0):
            if len(tasks) > 1:
                return SequentialPlanner().plan(request, context)
            return tasks
        spawned: list[Task] = []
        for task in tasks:
            child_id = f"{task.id}.sub"
            spawned.append(task)
            spawned.append(
                _task(child_id, task.capability, context.actor_id, [task.id], task.id)
            )
        return spawned
