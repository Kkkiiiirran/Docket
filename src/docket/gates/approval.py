"""Write checks bound to an exact payload and exact source versions."""

from __future__ import annotations

import hashlib
import json

from docket.models.core import Actor, Approval, Decision


def payload_hash(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class ApprovalGate:
    def check_write(
        self,
        actor: Actor,
        payload: dict,
        approval: Approval | None,
        current_versions: dict[str, str] | None = None,
    ) -> Decision:
        if not actor.can_execute:
            return Decision(allow=False, reason="actor cannot execute writes")
        if approval is None or approval.status != "live":
            return Decision(allow=False, reason="no live approval")
        if approval.payload_hash != payload_hash(payload):
            return Decision(allow=False, reason="payload hash mismatch")
        versions = current_versions or {}
        for resource_id, approved_version in approval.source_versions.items():
            if versions.get(resource_id) != approved_version:
                return Decision(allow=False, reason="source version mismatch")
        return Decision(allow=True, reason="write allowed")
