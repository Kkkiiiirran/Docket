"""Common-case tools. Reads go through the gates. Writes go through the sandbox."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from docket.gates.approval import payload_hash
from docket.models.core import Actor, Approval, MemoryRecord, Resource
from docket.state.artifacts import ArtifactStore
from docket.tools.court_units import CourtUnits
from docket.tools.sandbox import Sandbox


def resource_from_doc(doc: dict) -> Resource:
    text = str(doc.get("text") or "")
    return Resource(
        id=str(doc["id"]),
        matter=str(doc.get("matter") or ""),
        tier=str(doc.get("tier") or doc.get("visibility") or "matter_shared"),
        version=str(doc.get("version") or "v1"),
        text=text,
        source_start=0,
        source_end=len(text),
    )


class CaseWorld:
    def __init__(
        self,
        actor: Actor,
        documents: dict[str, dict],
        gates,
        memory,
        sandbox: Sandbox,
        approvals: dict[str, Approval],
        events,
        units: CourtUnits | None = None,
        artifacts: ArtifactStore | None = None,
    ) -> None:
        self.actor = actor
        self.documents = documents
        self.gates = gates
        self.memory = memory
        self.sandbox = sandbox
        self.approvals = approvals
        self.events = events
        self.units = units or CourtUnits()
        self.artifacts = artifacts or ArtifactStore()
        self.evidence: set[str] = set()
        self.rejected: set[str] = set()
        self.proposals: dict[str, dict] = {}
        self.faults: dict[str, str] = {}
        self.last_write: dict | None = None
        self.approval_specs: dict[str, dict] = {}
        self.before_write = None

    def arm_tool_failure(self, tool_name: str, error: str = "unavailable") -> None:
        self.faults[tool_name] = error

    def current_versions(self) -> dict[str, str]:
        versions: dict[str, str] = {}
        for doc_id, doc in self.documents.items():
            if "@" in str(doc_id):
                continue
            versions[str(doc.get("id") or doc_id)] = str(doc.get("version") or "v1")
        return versions


class CaseTools:
    def __init__(self, world: CaseWorld) -> None:
        self.world = world

    def bind(self) -> dict:
        return {
            "search_documents": self.search_documents,
            "read_document": self.read_document,
            "read_memory": self.read_memory,
            "write_memory": self.write_memory,
            "list_tasks": self.list_tasks,
            "prepare_action": self.prepare_action,
            "apply_action": self.apply_action,
            "list_documents": self.list_documents,
            "court_unit": self.court_unit,
        }

    def search_documents(self, args: dict) -> dict:
        query = str(args.get("query") or "").lower()
        hits = []
        for doc_id, doc in self.world.documents.items():
            resource = resource_from_doc(doc)
            decision = self.world.gates.guard_read(self.world.actor, resource)
            if not decision.allow:
                self.world.rejected.add(resource.id)
                continue
            if query and query not in resource.text.lower() and query not in resource.id.lower():
                continue
            hits.append({"id": resource.id, "version": resource.version})
        return {"status": "ok", "hits": hits}

    def list_documents(self, args: dict) -> dict:
        hits = []
        for doc_id, doc in self.world.documents.items():
            if "@" in str(doc_id):
                continue
            resource = resource_from_doc(doc)
            decision = self.world.gates.guard_read(self.world.actor, resource)
            if not decision.allow:
                self.world.rejected.add(resource.id)
                continue
            hits.append({"id": resource.id, "version": resource.version})
        return {"status": "ok", "hits": hits}

    def read_document(self, args: dict) -> dict:
        doc_id = str(args.get("id") or args.get("document_id") or "")
        doc = self.world.documents.get(doc_id)
        if doc is None:
            return {"status": "missing", "id": doc_id, "reason": "document not found"}
        resource = resource_from_doc(doc)
        decision = self.world.gates.guard_read(self.world.actor, resource)
        if not decision.allow:
            self.world.rejected.add(resource.id)
            return {
                "status": "denied",
                "id": resource.id,
                "reason": decision.reason,
            }
        self.world.evidence.add(resource.id)
        return {
            "status": "ok",
            "id": resource.id,
            "version": resource.version,
            "text": resource.text,
            "matter": resource.matter,
        }

    def read_memory(self, args: dict) -> dict:
        key = str(args.get("key") or "")
        if not key:
            exported = self.world.memory.export(self.world.actor)
            return {"status": "ok", "memory": exported}
        records = self.world.memory.recall(
            key, self.world.actor, datetime.now(timezone.utc)
        )
        values = [record.value.get("scalar", record.value) for record in records]
        return {"status": "ok", "key": key, "values": values}

    def write_memory(self, args: dict) -> dict:
        key = str(args.get("key") or "")
        if not key:
            return {"status": "invalid", "reason": "missing memory key"}
        value = args.get("value")
        source_id = str(args.get("source_id") or "tool")
        record = MemoryRecord(
            id=str(uuid.uuid4()),
            key=key,
            kind="fact",
            value={"scalar": value},
            valid_from=datetime.now(timezone.utc),
            valid_to=None,
            source_id=source_id,
            source_version=str(args.get("source_version") or "v1"),
            text_hash=hashlib.sha256(str(value).encode("utf-8")).hexdigest(),
            tier="matter_shared",
            produced_by="tool",
        )
        self.world.memory.write(record)
        return {"status": "ok", "key": key}

    def list_tasks(self, args: dict) -> dict:
        return {"status": "ok", "tasks": self.world.sandbox.export_state()["tasks"]}

    def prepare_action(self, args: dict) -> dict:
        payload = dict(args.get("payload") or args)
        payload.pop("task", None)
        action_id = str(payload.get("action_id") or payload.get("id") or "proposal")
        self.world.proposals[action_id] = payload
        return {"status": "prepared", "action_id": action_id, "payload": payload}

    def apply_action(self, args: dict) -> dict:
        payload = dict(args.get("payload") or args)
        payload.pop("task", None)
        if self.world.before_write is not None:
            # Intercept before the handler checks permission or approval.
            self.world.before_write(payload)
        approval_id = args.get("approval_id") or payload.get("approval_id")
        approval = self._approval_for(payload, approval_id)
        decision = self.world.gates.guard_write(
            self.world.actor, payload, approval, self.world.current_versions()
        )
        if not decision.allow:
            self.world.last_write = {
                "status": "needs_approval",
                "reason": decision.reason,
                "payload": payload,
            }
            return self.world.last_write
        kind = str(payload.get("kind") or payload.get("operation") or "task")
        if kind == "outbox":
            result = self.world.sandbox.write_outbox(payload)
        elif kind in {"calendar", "create_calendar_reminder"}:
            action_id = str(payload.get("action_id") or "")
            date = str(payload.get("date") or payload.get("remind_at") or "")[:10]
            result = self.world.sandbox.write_calendar(action_id, date)
        else:
            result = self.world.sandbox.write_task(payload)
        self.world.last_write = result
        return result

    def court_unit(self, args: dict) -> dict:
        unit_id = str(args.get("unit_id") or "")
        document_id = str(args.get("document_id") or "")
        return self.world.units.call(unit_id, document_id)

    def _approval_for(self, payload: dict, approval_id: object) -> Approval | None:
        if approval_id and str(approval_id) in self.world.approvals:
            return self.world.approvals[str(approval_id)]
        digest = payload_hash(payload)
        for approval in self.world.approvals.values():
            if approval.payload_hash == digest and approval.status == "live":
                return approval
        return None
