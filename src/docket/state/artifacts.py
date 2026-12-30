"""Case artifacts. A hearing correction updates only dependent summaries."""

from __future__ import annotations

import copy


class ArtifactStore:
    def __init__(self, initial: dict | None = None) -> None:
        self._data = copy.deepcopy(initial or {})

    def export(self) -> dict:
        return copy.deepcopy(self._data)

    def repair_hearing(self, hearing: str) -> None:
        summary = self._data.get("summary")
        if not isinstance(summary, dict):
            return
        depends = summary.get("depends_on") or []
        if "hearing" in depends or "hearing" in summary:
            summary["hearing"] = hearing
