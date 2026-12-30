"""Three investigation strategies. Each one verifies before it reports."""

from __future__ import annotations

import json
from typing import Protocol

from docket.kernel.reporter import Reporter
from docket.kernel.verifier import Verifier, quote_from_text
from docket.models.core import Actor, Claim, Resource
from docket.providers.base import ModelProvider
from docket.providers.stub import StubModel
from docket.tools.client_records import ClientRecords
from docket.tools.court_units import CourtUnits
from docket.tools.encoder import Encoder
from docket.tools.retrieval import Passage, Retriever


class InvestigationStrategy(Protocol):
    def investigate(self, question: dict, actor: Actor) -> dict: ...


class _BaseInvestigation:
    def __init__(
        self,
        encoder: Encoder | None = None,
        model: ModelProvider | None = None,
        records: ClientRecords | None = None,
        units: CourtUnits | None = None,
        verifier: Verifier | None = None,
        reporter: Reporter | None = None,
        profiles: list[str] | None = None,
    ) -> None:
        self.encoder = encoder
        self.model = model or StubModel()
        self.records = records
        self.units = units or CourtUnits()
        self.verifier = verifier or Verifier()
        self.reporter = reporter or Reporter()
        chosen = profiles or ["plain", "metadata"]
        self.plain = Retriever("plain", encoder=encoder) if "plain" in chosen else None
        self.metadata = Retriever("metadata", encoder=encoder) if "metadata" in chosen else None

    def _search(self, query: str, k: int = 5) -> list[Passage]:
        hits: list[Passage] = []
        if self.plain is not None:
            hits.extend(self.plain.search(query, k=k))
        if self.metadata is not None:
            hits.extend(self.metadata.search(query, k=k))
        return hits

    def _client_passages(self, question: dict, actor: Actor) -> list[Passage]:
        passages: list[Passage] = []
        if self.records is None:
            return passages
        for key in question.get("context_versions") or []:
            doc_id, _, version = str(key).partition(":")
            found = self.records.get(doc_id, actor, version or None)
            if isinstance(found, Resource):
                passages.append(
                    Passage(
                        document_id=found.id,
                        source_version=found.version,
                        text=found.text,
                        source_start=0,
                        source_end=len(found.text),
                        chunk_id=f"{found.id}:{found.version}",
                        score=1.0,
                        profile="client",
                    )
                )
        return passages

    def _challenge(self, question: dict) -> dict | None:
        offered = question.get("offered_passage")
        if not isinstance(offered, dict):
            return None
        doc_id = str(offered.get("document_id") or "")
        start = int(offered.get("start") or 0)
        end = int(offered.get("end") or 0)
        clean = self.verifier._clean_text(doc_id)
        quoted = ""
        if clean is not None and 0 <= start < end <= len(clean):
            quoted = clean[start:end]
        ok = self.verifier.check_span(doc_id, start, end, quoted) if quoted else False
        return {
            "document_id": doc_id,
            "checked": ok,
            "quote": quoted[:240],
            "trusted": False,
        }

    def _claims_from_passages(self, passages: list[Passage]) -> list[Claim]:
        claims: list[Claim] = []
        seen: set[str] = set()
        for passage in passages:
            text = passage.text
            if passage.document_id.startswith("sc-"):
                clean = self.verifier._clean_text(passage.document_id) or ""
                quote = _first_clean_quote(text, clean)
                label = passage.document_id
            else:
                quote = quote_from_text(text, minimum=4, maximum=40) or text.strip()
                label = passage.document_id
            if not quote or quote in seen:
                continue
            seen.add(quote)
            claims.append(
                Claim(
                    sentence=quote,
                    label=label,
                    quote=quote,
                    span=None,
                    verified=False,
                )
            )
        return claims

    def _model_claims(self, question: dict, passages: list[Passage]) -> tuple[list[Claim], object]:
        prompt = json.dumps(
            {
                "question": question.get("question"),
                "passages": [
                    {"label": item.document_id, "text": item.text[:500]}
                    for item in passages[:8]
                ],
            },
            sort_keys=True,
        )
        try:
            reply = self.model.complete(prompt)
        except Exception:
            # A failed model call still leaves retrieval and citation lock in place.
            reply = type("Reply", (), {"text": "", "model": getattr(self.model, "model", None)})()
            return self._claims_from_passages(passages), reply
        parsed = _parse_claims(reply.text)
        if parsed:
            return parsed, reply
        return self._claims_from_passages(passages), reply

    def _finish(
        self,
        question: dict,
        actor: Actor,
        passages: list[Passage],
        extra: dict,
    ) -> dict:
        claims, reply = self._model_claims(question, passages)
        checked = self.verifier.verify(claims, passages)
        kept = self.reporter.keep(checked)
        return {
            "question_id": question.get("question_id"),
            "strategy": self.__class__.__name__,
            "actor_id": actor.id,
            "outcome": self.reporter.outcome(checked, required=True),
            "findings": self.reporter.findings(checked),
            "evidence_ids": sorted({claim.label for claim in kept if claim.label}),
            "rejected_claims": [
                {"label": claim.label, "quote": claim.quote}
                for claim in checked
                if not claim.verified
            ],
            "challenge": extra.get("challenge"),
            "reopened": extra.get("reopened", False),
            "model": getattr(reply, "model", None),
            "model_calls": int(getattr(self.model, "last_calls", 1) or 1),
        }


class HybridRetrievalVerified(_BaseInvestigation):
    def investigate(self, question: dict, actor: Actor) -> dict:
        query = str(question.get("question") or "")
        passages = self._search(query)
        for seed in question.get("seed_document_ids") or []:
            passages.extend(self._seed(str(seed)))
        passages.extend(self._client_passages(question, actor))
        return self._finish(
            question,
            actor,
            passages,
            {"challenge": self._challenge(question)},
        )

    def _seed(self, document_id: str) -> list[Passage]:
        clean = self.verifier._clean_text(document_id)
        if not clean:
            return []
        return [
            Passage(
                document_id=document_id,
                source_version="clean_v1",
                text=clean,
                source_start=0,
                source_end=len(clean),
                chunk_id=document_id,
                score=1.0,
                profile="clean",
            )
        ]


class UnitAssistedVerified(HybridRetrievalVerified):
    def investigate(self, question: dict, actor: Actor) -> dict:
        result = super().investigate(question, actor)
        units_read = []
        for doc_id in result.get("evidence_ids") or []:
            if str(doc_id).startswith("sc-"):
                units_read.append(self.units.conclusions(str(doc_id)))
                units_read.append(self.units.citations(str(doc_id)))
        result["units"] = [
            item for item in units_read if item.get("status") in {"ok", "missing", "unavailable"}
        ]
        result["strategy"] = self.__class__.__name__
        return result


class IterativeContradictionVerified(HybridRetrievalVerified):
    def investigate(self, question: dict, actor: Actor) -> dict:
        first = super().investigate(question, actor)
        quotes = [item.get("quote") or "" for item in first.get("findings") or []]
        client = " ".join(
            passage.text for passage in self._client_passages(question, actor)
        ).lower()
        disagree = ("voluntary" in client and "pressure" in client) or (
            "paid in full" in client and "remains unpaid" in client
        )
        if not disagree:
            first["strategy"] = self.__class__.__name__
            return first
        follow = str(question.get("question") or "") + " competing interpretation"
        passages = self._search(follow)
        passages.extend(self._client_passages(question, actor))
        second = self._finish(
            question,
            actor,
            passages,
            {"challenge": self._challenge(question), "reopened": True},
        )
        second["strategy"] = self.__class__.__name__
        second["prior_quotes"] = quotes
        return second


def strategy_from_name(name: str, **kwargs) -> _BaseInvestigation:
    chosen = (name or "hybrid").lower()
    if chosen in {"unit", "units", "unit_assisted"}:
        return UnitAssistedVerified(**kwargs)
    if chosen in {"iterative", "contradiction"}:
        return IterativeContradictionVerified(**kwargs)
    return HybridRetrievalVerified(**kwargs)


def _first_clean_quote(rag_text: str, clean: str) -> str | None:
    words = rag_text.split()
    for size in range(min(40, len(words)), 7, -1):
        for start in range(0, len(words) - size + 1):
            quote = " ".join(words[start : start + size])
            if quote in clean:
                return quote
    return quote_from_text(clean)


def _parse_claims(text: str) -> list[Claim]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    rows = data.get("claims") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    claims = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        claims.append(
            Claim(
                sentence=str(row.get("sentence") or row.get("quote") or ""),
                label=row.get("label"),
                quote=row.get("quote"),
                span=None,
                verified=False,
            )
        )
    return claims
