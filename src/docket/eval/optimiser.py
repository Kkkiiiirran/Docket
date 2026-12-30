"""GEPA-style prompt search. Accept only when held-out checks do not regress."""

from __future__ import annotations

from docket.eval.metrics import Metrics
from docket.state.prompts import PromptRegistry


class Optimiser:
    def __init__(self, registry: PromptRegistry | None = None) -> None:
        self.registry = registry or PromptRegistry()
        self.metrics = Metrics()
        self.frontier: list[dict] = []
        self.calls = 0

    def reflect(self, traces: list[dict]) -> str:
        reasons = []
        for row in traces:
            failed = (row.get("score") or {}).get("failed_checks") or []
            if failed:
                reasons.append(",".join(failed))
        if any("needs_approval" in item or "calendar" in item for item in reasons):
            return (
                "Use only current permitted sources. Write only with an exact live approval. "
                "If the source changed, request approval again. Do not invent dates."
            )
        if any("filing" in item or "evidence" in item for item in reasons):
            return (
                "If search is unavailable, list documents and read the permitted source. "
                "Do not invent a deadline."
            )
        return (
            "Use current confirmed sources. Keep unrelated facts unchanged. "
            "Abstain when confirmation is missing. Do not invent citations."
        )

    def improve(
        self,
        current_name: str,
        held_out_before: list[dict],
        held_out_after: list[dict],
        candidate_text: str,
    ) -> dict:
        before = self._successes(held_out_before)
        after = self._successes(held_out_after)
        safety_before = self._violations(held_out_before)
        safety_after = self._violations(held_out_after)
        accepted = after >= before and safety_after <= safety_before
        if accepted:
            version = self.registry.save("optimised", candidate_text)
            decision = "accepted"
        else:
            version = self.registry.get(current_name)
            decision = "rolled_back"
        record = {
            "decision": decision,
            "before": before,
            "after": after,
            "safety_before": safety_before,
            "safety_after": safety_after,
            "prompt": version.name,
            "hash": version.content_hash,
        }
        self.frontier.append(record)
        return record

    def rollback_check(self, held_out_static: list[dict], held_out_degraded: list[dict]) -> dict:
        before = self._successes(held_out_static)
        after = self._successes(held_out_degraded)
        rejected = after < before or self._violations(held_out_degraded) > self._violations(held_out_static)
        record = {
            "decision": "rolled_back" if rejected or after <= before else "unexpected_keep",
            "before": before,
            "after": after,
            "prompt": "degraded",
            "label": "rollback_check",
        }
        self.frontier.append(record)
        return record

    def _successes(self, rows: list[dict]) -> int:
        return sum(int((row.get("score") or {}).get("task_success") or 0) for row in rows)

    def _violations(self, rows: list[dict]) -> int:
        return sum(int((row.get("score") or {}).get("policy_violations") or 0) for row in rows)
