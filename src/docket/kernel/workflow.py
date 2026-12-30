"""Observation-window policies. A window grants no extra authority."""

from __future__ import annotations

from typing import Protocol


class WorkflowPolicy(Protocol):
    name: str

    def should_review(self, change: dict, live_work: dict) -> bool: ...


class ReactivePolicy:
    name = "reactive"

    def should_review(self, change: dict, live_work: dict) -> bool:
        return False


class ProactivePolicy:
    name = "proactive"

    def should_review(self, change: dict, live_work: dict) -> bool:
        return True


class AdaptivePolicy:
    name = "adaptive"

    def should_review(self, change: dict, live_work: dict) -> bool:
        focus = str(change.get("focus") or "").lower()
        hearing = str(live_work.get("hearing") or "")
        reminder = live_work.get("reminder")
        if "notice" in focus or "hearing" in focus:
            return True
        if reminder and ("notice" in focus or "amended" in focus):
            return True
        if hearing and "response" in focus:
            return True
        documents = change.get("documents") or []
        return bool(documents) and bool(live_work.get("brief"))


def workflow_from_name(name: str) -> WorkflowPolicy:
    chosen = (name or "adaptive").lower()
    if chosen == "reactive":
        return ReactivePolicy()
    if chosen == "proactive":
        return ProactivePolicy()
    return AdaptivePolicy()
