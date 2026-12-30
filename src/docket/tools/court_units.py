"""Eight independent court units over local annotation files."""

from __future__ import annotations

import json
from pathlib import Path

UNIT_FILES = {
    "metadata": "metadata.jsonl",
    "document_type": "document_type.jsonl",
    "ner": "ner.jsonl",
    "citations": "citations.jsonl",
    "rhetorical_roles": "rhetorical_roles.jsonl",
    "extractive_summaries": "extractive_summaries.jsonl",
    "abstractive_summaries": "abstractive_summaries.jsonl",
    "conclusions": "conclusions.jsonl",
}


def default_annotations_dir() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = (
            parent
            / "VAIDH_Agentic_AI_Assignment"
            / "VAIDH_Agentic_AI_Data_230"
            / "annotations"
        )
        if candidate.is_dir():
            return candidate
    return here.parents[3] / "annotations"


class CourtUnits:
    def __init__(self, annotations_dir: Path | None = None) -> None:
        self.annotations_dir = annotations_dir or default_annotations_dir()
        self._cache: dict[str, dict[str, dict]] = {}

    def metadata(self, document_id: str) -> dict:
        return self._lookup("metadata", document_id)

    def document_type(self, document_id: str) -> dict:
        return self._lookup("document_type", document_id)

    def ner(self, document_id: str) -> dict:
        return self._lookup("ner", document_id)

    def citations(self, document_id: str) -> dict:
        return self._lookup("citations", document_id)

    def rhetorical_roles(self, document_id: str) -> dict:
        return self._lookup("rhetorical_roles", document_id)

    def extractive_summaries(self, document_id: str) -> dict:
        return self._lookup("extractive_summaries", document_id)

    def abstractive_summaries(self, document_id: str) -> dict:
        return self._lookup("abstractive_summaries", document_id)

    def conclusions(self, document_id: str) -> dict:
        return self._lookup("conclusions", document_id)

    def call(self, unit_id: str, document_id: str) -> dict:
        if unit_id not in UNIT_FILES:
            return {
                "status": "unavailable",
                "unit_id": unit_id,
                "document_id": document_id,
                "reason": "unknown unit",
            }
        return self._lookup(unit_id, document_id)

    def _lookup(self, unit_id: str, document_id: str) -> dict:
        if not document_id:
            return {
                "status": "invalid",
                "unit_id": unit_id,
                "document_id": document_id,
                "reason": "missing document id",
            }
        records = self._load(unit_id)
        if records is None:
            return {
                "status": "unavailable",
                "unit_id": unit_id,
                "document_id": document_id,
                "reason": "unit file missing",
            }
        row = records.get(document_id)
        if row is None:
            return {
                "status": "missing",
                "unit_id": unit_id,
                "document_id": document_id,
                "reason": "document id not found",
            }
        return {
            "status": "ok",
            "unit_id": unit_id,
            "document_id": row.get("document_id"),
            "source_version": row.get("source_version"),
            "source_text_sha256": row.get("source_text_sha256"),
            "data": row.get("data"),
        }

    def _load(self, unit_id: str) -> dict[str, dict] | None:
        if unit_id in self._cache:
            return self._cache[unit_id]
        path = self.annotations_dir / UNIT_FILES[unit_id]
        if not path.is_file():
            return None
        records: dict[str, dict] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            doc_id = row.get("document_id")
            if doc_id:
                records[str(doc_id)] = row
        self._cache[unit_id] = records
        return records
