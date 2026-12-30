"""Run ready tasks through a task handler."""

from __future__ import annotations

from collections.abc import Callable

from docket.kernel.budget import BudgetAccountant
from docket.kernel.selector import Selector
from docket.models.core import Task
from docket.state.events import EventLog
from docket.state.tasks import TaskGraph
from docket.tools.registry import ToolRegistry

TaskHandler = Callable[[Task, str], dict]


class Executor:
    def __init__(
        self,
        registry: ToolRegistry,
        budget: BudgetAccountant,
        events: EventLog,
        selector: Selector | None = None,
        step_ceiling: int = 20,
    ) -> None:
        self.registry = registry
        self.budget = budget
        self.events = events
        self.selector = selector or Selector()
        self.step_ceiling = step_ceiling

    def run(
        self,
        tasks: list[Task],
        graph: TaskGraph,
        handler: TaskHandler,
        on_task_completed: Callable[[str], None] | None = None,
    ) -> list[dict]:
        observations: list[dict] = []
        pending = {task.id: task for task in tasks}
        steps = 0
        while pending and steps < self.step_ceiling:
            ready = [
                task
                for task in pending.values()
                if all(self._done(graph, dep) for dep in task.deps)
            ]
            if not ready:
                break
            for task in ready:
                steps += 1
                if steps > self.step_ceiling:
                    break
                graph.update(task.id, status="running")
                tool_name = self.selector.select(task, self.registry)
                result = handler(task, tool_name)
                observations.append(
                    {"task_id": task.id, "tool": tool_name, "result": result}
                )
                graph.update(task.id, status="done")
                pending.pop(task.id)
                if on_task_completed is not None:
                    on_task_completed(task.id)
        return observations

    def _done(self, graph: TaskGraph, task_id: str) -> bool:
        for task in graph.list_tasks():
            if task.id == task_id:
                return task.status == "done"
        return False
