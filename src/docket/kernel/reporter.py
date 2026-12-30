"""Publish only verified claims. A required claim with no span becomes abstention."""

from __future__ import annotations

from docket.models.core import Claim


class Reporter:
    def keep(self, claims: list[Claim]) -> list[Claim]:
        return [claim for claim in claims if claim.verified and claim.span is not None]

    def outcome(self, claims: list[Claim], required: bool) -> str:
        kept = self.keep(claims)
        if required and not kept:
            return "abstained"
        return "success"

    def findings(self, claims: list[Claim]) -> list[dict]:
        return [
            {
                "sentence": claim.sentence,
                "label": claim.label,
                "quote": claim.quote,
                "span": list(claim.span) if claim.span else None,
            }
            for claim in self.keep(claims)
        ]
