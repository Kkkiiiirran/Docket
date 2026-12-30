"""Task graph storage. Parallel ready() is used from Phase 2."""

from __future__ import annotations

import json

from docket.models.core import Task
from docket.state.store import Store


class TaskGraph:
    def __init__(self, store: Store) -> None:
        self.store = store

    def add(self, task: Task, due: str | None = None) -> None:
        conn = self.store.connect()
        conn.execute(
            """
            INSERT INTO tasks (
                id, parent_id, deps, capability, owner_id, status, approval_id, due
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                task.parent_id,
                json.dumps(task.deps),
                task.capability,
                task.owner_id,
                task.status,
                task.approval_id,
                due,
            ),
        )
        conn.commit()

    def update(self, task_id: str, **fields: object) -> None:
        if not fields:
            return
        allowed = {"parent_id", "capability", "owner_id", "status", "approval_id", "due"}
        assignments = []
        values: list[object] = []
        for name, value in fields.items():
            if name not in allowed:
                raise ValueError(f"unknown task field: {name}")
            assignments.append(f"{name} = ?")
            values.append(value)
        values.append(task_id)
        conn = self.store.connect()
        conn.execute(
            f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?",
            values,
        )
        conn.commit()

    def ready(self) -> list[Task]:
        tasks = self.list_tasks()
        done = {task.id for task in tasks if task.status == "done"}
        return [
            task
            for task in tasks
            if task.status == "pending" and all(dep in done for dep in task.deps)
        ]

    def list_tasks(self) -> list[Task]:
        conn = self.store.connect()
        rows = conn.execute("SELECT * FROM tasks").fetchall()
        return [self._to_task(row) for row in rows]

    def export(self) -> dict:
        conn = self.store.connect()
        rows = conn.execute("SELECT id, owner_id, due, status FROM tasks").fetchall()
        return {
            row["id"]: {
                "owner": row["owner_id"],
                "due": row["due"],
                "status": row["status"],
            }
            for row in rows
        }

    def _to_task(self, row: object) -> Task:
        mapping = dict(row)
        return Task(
            id=mapping["id"],
            parent_id=mapping["parent_id"],
            deps=json.loads(mapping["deps"]),
            capability=mapping["capability"],
            owner_id=mapping["owner_id"],
            status=mapping["status"],
            approval_id=mapping["approval_id"],
        )
