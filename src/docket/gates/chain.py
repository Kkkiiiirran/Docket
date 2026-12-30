"""Run gate checks in fixed order and record each decision."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from docket.gates.access import AccessGate
from docket.gates.approval import ApprovalGate
from docket.models.core import Actor, Approval, Decision, Event, Resource
from docket.state.events import EventLog


class GateChain:
    def __init__(
        self,
        access: AccessGate,
        approval: ApprovalGate,
        events: EventLog,
    ) -> None:
        self.access = access
        self.approval = approval
        self.events = events

    def guard_read(self, actor: Actor, resource: Resource) -> Decision:
        decision = self.access.check_read(actor, resource)
        self._log(actor.id, "read", resource.id, decision)
        return decision

    def guard_write(
        self,
        actor: Actor,
        payload: dict,
        approval: Approval | None,
        current_versions: dict[str, str] | None = None,
    ) -> Decision:
        decision = self.approval.check_write(
            actor, payload, approval, current_versions
        )
        self._log(actor.id, "write", approval.id if approval else "", decision)
        return decision

    def _log(self, actor_id: str, action: str, target: str, decision: Decision) -> None:
        self.events.append(
            Event(
                id=str(uuid.uuid4()),
                ts=datetime.now(timezone.utc),
                type="access.checked",
                actor_id=actor_id,
                task_id=None,
                inputs={"action": action, "target": target},
                outputs={"allow": decision.allow, "reason": decision.reason},
            )
        )
