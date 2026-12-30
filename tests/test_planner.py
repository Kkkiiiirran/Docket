from docket.kernel.budget import BudgetAccountant
from docket.kernel.planner import (
    ParallelPlanner,
    SequentialPlanner,
    SingleToolPlanner,
    SubAgentPlanner,
)
from docket.models.core import Context, Request

GOAL = "Prepare a hearing summary and client document checklist independently"
CONTEXT = Context(actor_id="actor-1", matter="A")
REQUEST = Request(text=GOAL, actor_id="actor-1", matter="A")


def test_parallel_planner_keeps_independent_tasks():
    tasks = ParallelPlanner().plan(REQUEST, CONTEXT)
    assert [task.id for task in tasks] == ["hearing_summary", "checklist"]
    assert all(task.deps == [] for task in tasks)


def test_sequential_planner_orders_tasks():
    tasks = SequentialPlanner().plan(REQUEST, CONTEXT)
    assert tasks[0].deps == []
    assert tasks[1].deps == ["hearing_summary"]


def test_single_tool_planner_emits_one_task():
    tasks = SingleToolPlanner().plan(REQUEST, CONTEXT)
    assert len(tasks) == 1
    assert tasks[0].id == "work"


def test_subagent_planner_spawns_when_budget_allows():
    budget = BudgetAccountant(20, 40)
    tasks = SubAgentPlanner(budget).plan(REQUEST, CONTEXT)
    assert any(task.parent_id == "hearing_summary" for task in tasks)


def test_subagent_planner_falls_back_when_budget_is_tight():
    budget = BudgetAccountant(0, 40)
    tasks = SubAgentPlanner(budget).plan(REQUEST, CONTEXT)
    assert [task.id for task in tasks] == ["hearing_summary", "checklist"]
    assert tasks[1].deps == ["hearing_summary"]
