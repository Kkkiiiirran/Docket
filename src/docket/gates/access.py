"""Matter scope and visibility checks. The two checks stay separate."""

from docket.models.core import Actor, Decision, Resource


class AccessGate:
    def check_read(self, actor: Actor, resource: Resource) -> Decision:
        if resource.matter not in actor.matters:
            return Decision(allow=False, reason="matter scope denied")
        if resource.tier not in actor.tiers:
            return Decision(allow=False, reason="visibility tier denied")
        return Decision(allow=True, reason="read allowed")
