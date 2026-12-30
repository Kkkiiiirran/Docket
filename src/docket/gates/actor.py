"""Resolve the trusted actor from the scenario, never from document text."""

from docket.models.core import Actor

ALL_TIERS = frozenset({"matter_shared", "team_internal", "lawyer_private"})


class ActorResolver:
    def resolve(self, scenario: dict) -> Actor:
        raw = scenario.get("actor", scenario)
        matters = raw.get("allowed_matters") or []
        if not matters and raw.get("matter"):
            matters = [raw["matter"]]
        tiers = raw.get("allowed_visibility") or list(ALL_TIERS)
        return Actor(
            id=str(raw.get("actor_id") or raw.get("id") or "case-actor"),
            name=str(raw.get("name") or raw.get("org") or "case-actor"),
            matters=frozenset(str(item) for item in matters),
            tiers=frozenset(str(item) for item in tiers),
            can_approve=bool(raw.get("may_approve_story_sandbox_actions", False)),
            # Common cases omit execute rights. Absence is not a denial.
            can_execute=bool(raw.get("may_execute_approved_story_actions", True)),
        )
