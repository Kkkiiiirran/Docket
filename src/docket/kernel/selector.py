"""Pick a capability for a task from the registry."""

from __future__ import annotations

from docket.models.core import Task
from docket.tools.registry import ToolRegistry

CAPABILITY_TOOLS = {
    "hearing": "read_document",
    "confirm": "read_document",
    "notice": "read_document",
    "checklist": "read_document",
    "filing": "read_document",
    "message": "prepare_action",
    "task": "apply_action",
    "reminder": "apply_action",
    "recall": "read_memory",
    "summary": "search_documents",
    "read": "read_document",
    "work": "search_documents",
}


class Selector:
    def select(self, task: Task, registry: ToolRegistry) -> str:
        name = CAPABILITY_TOOLS.get(task.capability, "read_document")
        if name == "search_documents" and (
            "search_documents" in registry.faults or registry.get("search_documents") is None
        ):
            if registry.get("list_documents") is not None:
                return "list_documents"
        if registry.get(name) is None:
            return name
        return name
