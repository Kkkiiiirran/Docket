"""Apply common benchmark events in order. Future events stay hidden."""

from __future__ import annotations

import re

KNOWN_EVENTS = {
    "document_added",
    "session",
    "tool_failure",
    "after_task_completed",
    "write_failure",
    "restart",
    "repeat_event",
}

SUPERSEDES = re.compile(r"supersedes\s+([A-Za-z0-9_-]+)", re.IGNORECASE)


class EventScript:
    def __init__(self) -> None:
        self.pending: list[dict] = []
        self.tool_faults: dict[str, str] = {}
        self.sessions: list[str] = []
        self.write_fault: dict | None = None
        self.restart_before_goal = False
        self.after_goal: list[dict] = []
        self.superseded: set[str] = set()

    def apply_before_goal(self, events: list[dict], documents: dict[str, dict]) -> list[dict]:
        applied: list[dict] = []
        self.pending = []
        self.tool_faults = {}
        self.sessions = []
        self.write_fault = None
        self.restart_before_goal = False
        self.after_goal = []
        self.superseded = set()
        write_armed = False
        for event in events:
            event_type = event.get("type")
            if event_type not in KNOWN_EVENTS:
                applied.append({"type": event_type, "status": "unknown"})
                continue
            if event_type == "document_added":
                applied.append(self._add_document(event, documents))
                continue
            if event_type == "session":
                text = str(event.get("text") or "")
                self.sessions.append(text)
                applied.append({"type": "session", "status": "applied"})
                continue
            if event_type == "after_task_completed":
                # Nested document stays hidden until the named task finishes.
                self.pending.append(event)
                applied.append(
                    {
                        "type": event_type,
                        "status": "waiting",
                        "task": event.get("task"),
                    }
                )
                continue
            if event_type == "tool_failure":
                tool_name = str(event.get("tool") or "")
                if tool_name:
                    self.tool_faults[tool_name] = str(event.get("error") or "unavailable")
                applied.append({"type": event_type, "status": "armed", "tool": tool_name})
                continue
            if event_type == "write_failure":
                self.write_fault = dict(event)
                write_armed = True
                applied.append(
                    {
                        "type": event_type,
                        "status": "armed",
                        "tool": event.get("tool"),
                        "mode": event.get("mode"),
                    }
                )
                continue
            if event_type == "restart":
                if write_armed:
                    self.after_goal.append(event)
                    applied.append({"type": event_type, "status": "queued"})
                else:
                    self.restart_before_goal = True
                    applied.append({"type": event_type, "status": "applied"})
                continue
            if event_type == "repeat_event":
                self.after_goal.append(event)
                applied.append({"type": event_type, "status": "queued"})
                continue
            applied.append({"type": event_type, "status": "recorded"})
        return applied

    def apply_immediate(self, events: list[dict], documents: dict[str, dict]) -> list[dict]:
        return self.apply_before_goal(events, documents)

    def apply_after_task(self, task_id: str, documents: dict[str, dict]) -> list[dict]:
        applied: list[dict] = []
        remaining: list[dict] = []
        for event in self.pending:
            if event.get("task") != task_id:
                remaining.append(event)
                continue
            nested = event.get("then") or {}
            if nested.get("type") == "document_added":
                applied.append(self._add_document(nested, documents))
            else:
                applied.append({"type": nested.get("type"), "status": "recorded"})
        self.pending = remaining
        return applied

    def _add_document(self, event: dict, documents: dict[str, dict]) -> dict:
        document = event.get("document") or {}
        doc_id = document.get("id")
        if doc_id:
            documents[doc_id] = document
        self._mark_superseded(str(document.get("text") or ""), documents)
        return {"type": "document_added", "status": "applied", "id": doc_id}

    def _mark_superseded(self, text: str, documents: dict[str, dict]) -> None:
        match = SUPERSEDES.search(text)
        if not match:
            return
        old_id = match.group(1)
        if old_id not in documents:
            return
        self.superseded.add(old_id)
        current = str(documents[old_id].get("version") or "v1")
        if not current.endswith(":superseded"):
            documents[old_id] = dict(documents[old_id])
            documents[old_id]["version"] = f"{current}:superseded"
