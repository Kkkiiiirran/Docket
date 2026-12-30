"""Citation lock. A quote must be an exact substring of the labelled passage."""

from __future__ import annotations

import json
from pathlib import Path

from docket.models.core import Claim
from docket.tools.encoder import pack_root
from docket.tools.retrieval import Passage

COURT_VERSIONS = {"clean_v1", "rag_plain", "rag_metadata"}
CONTEXT_PREFIX = "DOCUMENT CONTEXT"


class Verifier:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or pack_root()
        self._judgments: dict[str, str] | None = None

    def verify(self, claims: list[Claim], passages: list[Passage]) -> list[Claim]:
        by_label = {passage.document_id: passage for passage in passages}
        checked: list[Claim] = []
        for claim in claims:
            checked.append(self._check(claim, by_label, passages))
        return checked

    def _check(
        self,
        claim: Claim,
        by_label: dict[str, Passage],
        passages: list[Passage],
    ) -> Claim:
        quote = (claim.quote or "").strip()
        label = claim.label
        if not quote or not label:
            return claim.model_copy(update={"verified": False, "span": None})
        if quote.startswith(CONTEXT_PREFIX):
            return claim.model_copy(update={"verified": False, "span": None})
        passage = by_label.get(label)
        source_text = passage.text if passage is not None else ""
        version = passage.source_version if passage is not None else ""
        court = version in COURT_VERSIONS or label.startswith("sc-")
        if court:
            words = quote.split()
            if not 8 <= len(words) <= 40:
                return claim.model_copy(update={"verified": False, "span": None})
            clean = self._clean_text(label)
            if clean is None or quote not in clean:
                return claim.model_copy(update={"verified": False, "span": None})
            start = clean.find(quote)
            return claim.model_copy(
                update={"verified": True, "span": (start, start + len(quote))}
            )
        haystack = source_text
        if not haystack:
            for item in passages:
                if item.document_id == label:
                    haystack = item.text
                    break
        if quote not in haystack:
            return claim.model_copy(update={"verified": False, "span": None})
        start = haystack.find(quote)
        return claim.model_copy(
            update={"verified": True, "span": (start, start + len(quote))}
        )

    def check_span(self, document_id: str, start: int, end: int, quoted: str) -> bool:
        text = self._clean_text(document_id)
        if text is None:
            return False
        if start < 0 or end > len(text) or start >= end:
            return False
        return text[start:end] == quoted

    def _clean_text(self, document_id: str) -> str | None:
        if self._judgments is None:
            self._judgments = _load_judgments(self.root / "documents" / "judgments.jsonl")
        return self._judgments.get(document_id)


def quote_from_text(text: str, minimum: int = 8, maximum: int = 40) -> str | None:
    words = text.split()
    if len(words) < minimum:
        return None
    return " ".join(words[: min(maximum, len(words))])


def _load_judgments(path: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        doc_id = row.get("document_id")
        if doc_id:
            found[str(doc_id)] = str(row.get("text") or "")
    return found
