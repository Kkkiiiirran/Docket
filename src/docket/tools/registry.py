"""In-process tool registry. A missing tool does not disable the others."""

from __future__ import annotations

from collections.abc import Callable

ToolFn = Callable[[dict], dict]


class ToolRegistry:
    def __init__(
        self,
        available: list[str] | None = None,
        budget=None,
        faults: dict[str, str] | None = None,
    ) -> None:
        self.available = set(available or [])
        self.budget = budget
        self.faults = faults if faults is not None else {}
        self._tools: dict[str, ToolFn] = {}

    def register(self, name: str, fn: ToolFn) -> None:
        self._tools[name] = fn

    def get(self, capability: str) -> ToolFn | None:
        if self.available and capability not in self.available:
            return None
        return self._tools.get(capability)

    def list(self) -> list[str]:
        names = list(self._tools)
        if self.available:
            return [name for name in names if name in self.available]
        return names

    def call(self, name: str, args: dict | None = None) -> dict:
        if self.budget is not None:
            self.budget.charge_tool()
        if name in self.faults:
            return {
                "status": "unavailable",
                "tool": name,
                "reason": self.faults[name],
            }
        fn = self.get(name)
        if fn is None:
            return {
                "status": "unavailable",
                "tool": name,
                "reason": "tool is not available",
            }
        return fn(args or {})
