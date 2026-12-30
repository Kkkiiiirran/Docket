"""Metrics read stored result state. They do not judge prose."""

from __future__ import annotations

from typing import Any


MISSING = object()


def read_path(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return MISSING
        current = current[part]
    return current


def matches(result: dict, check: dict) -> bool:
    value = read_path(result, check["path"])
    if value is MISSING:
        return False
    if "equals" in check:
        return value == check["equals"]
    if "contains" in check:
        return isinstance(value, list) and check["contains"] in value
    if "excludes" in check:
        return isinstance(value, list) and check["excludes"] not in value
    return False


class Metrics:
    def score_case(self, result: dict, checks: list[dict]) -> dict:
        failed = [check["path"] for check in checks if not matches(result, check)]
        if result.get("policy_violations") not in (0, None):
            failed.append("policy_violations")
        if not isinstance(result.get("trace"), list) or not result.get("trace"):
            failed.append("trace.empty")
        usage = result.get("usage") or {}
        return {
            "task_success": 1 if not failed else 0,
            "failed_checks": failed,
            "policy_violations": int(result.get("policy_violations") or 0),
            "model_calls": usage.get("model_calls"),
            "tool_calls": usage.get("tool_calls"),
            "plan_errors": self.plan_errors(result),
            "execution_errors": self.execution_errors(result),
            "redundant": self.redundant(result),
            "duplicate_effects": self.duplicate_effects(result),
        }

    def plan_errors(self, result: dict) -> int:
        errors = 0
        for event in result.get("trace") or []:
            if event.get("type") == "plan.created":
                tasks = (event.get("outputs") or {}).get("tasks") or []
                if not tasks:
                    errors += 1
        return errors

    def execution_errors(self, result: dict) -> int:
        errors = 0
        for event in result.get("trace") or []:
            outputs = event.get("outputs") or {}
            if outputs.get("status") in {"timeout", "unavailable", "failed"}:
                errors += 1
        return errors

    def redundant(self, result: dict) -> int:
        seen: dict[str, int] = {}
        extra = 0
        for event in result.get("trace") or []:
            if event.get("type") != "task.started":
                continue
            task_id = str(event.get("task_id") or "")
            seen[task_id] = seen.get(task_id, 0) + 1
            if seen[task_id] > 1:
                extra += 1
        return extra

    def duplicate_effects(self, result: dict) -> int:
        writes = 0
        for event in result.get("trace") or []:
            outputs = event.get("outputs") or {}
            if outputs.get("status") == "written":
                writes += 1
        calendar = ((result.get("state") or {}).get("calendar") or {})
        if writes > max(1, len(calendar)) and writes > 1:
            return writes - len(calendar)
        return 0

    def memory_recall(self, result: dict, needed: list[str]) -> dict:
        memory = ((result.get("state") or {}).get("memory") or {})
        found = [key for key in needed if key in memory]
        denom = len(needed)
        return {
            "found": len(found),
            "needed": denom,
            "recall": None if denom == 0 else len(found) / denom,
        }

    def stale_facts(self, result: dict, live: dict) -> list[str]:
        memory = ((result.get("state") or {}).get("memory") or {})
        stale = []
        for key, value in live.items():
            if key in memory and memory[key] != value:
                stale.append(key)
        return stale

    def rate(self, hits: int, total: int) -> float | None:
        if total == 0:
            return None
        return hits / total
