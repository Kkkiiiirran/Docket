"""Versioned client records. A read still passes the access gate."""

from __future__ import annotations

import json
from pathlib import Path

from docket.gates.chain import GateChain
from docket.models.core import Actor, Decision, Resource
from docket.tools.encoder import pack_root


class ClientRecords:
    def __init__(
        self,
        gates: GateChain,
        root: Path | None = None,
        allowed_versions: list[str] | None = None,
    ) -> None:
        self.gates = gates
        self.root = root or pack_root()
        self.allowed = set(allowed_versions or [])
        self._rows = _load_documents(self.root / "story" / "documents.jsonl")

    def get(self, resource_id: str, actor: Actor, version: str | None = None) -> Resource | Decision:
        matches = [
            row
            for row in self._rows
            if row.get("document_id") == resource_id
            and (version is None or row.get("version") == version)
        ]
        if self.allowed:
            matches = [
                row
                for row in matches
                if f"{row.get('document_id')}:{row.get('version')}" in self.allowed
            ]
        if not matches:
            return Decision(allow=False, reason="record is unavailable")
        row = matches[-1]
        text = str(row.get("text") or "")
        resource = Resource(
            id=str(row["document_id"]),
            matter=str(row.get("matter") or ""),
            tier=str(row.get("visibility") or "matter_shared"),
            version=str(row.get("version") or "v1"),
            text=text,
            source_start=0,
            source_end=len(text),
        )
        decision = self.gates.guard_read(actor, resource)
        if not decision.allow:
            return decision
        return resource


def _load_documents(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows
