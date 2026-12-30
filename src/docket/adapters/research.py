"""Research runner for R01, R02, and the R03 evolving-context demonstration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from docket.gates.access import AccessGate
from docket.gates.actor import ActorResolver
from docket.gates.approval import ApprovalGate
from docket.gates.chain import GateChain
from docket.kernel.investigate import strategy_from_name
from docket.providers.base import ModelProvider
from docket.providers.stub import StubModel
from docket.state.events import EventLog
from docket.state.store import Store
from docket.tools.client_records import ClientRecords
from docket.tools.encoder import Encoder, pack_root

REQUIRED = {"R01", "R02"}


class ResearchRunner:
    def __init__(
        self,
        model: ModelProvider | None = None,
        encoder: Encoder | None = None,
        root: Path | None = None,
        profiles: list[str] | None = None,
        store: Store | None = None,
    ) -> None:
        self.root = root or pack_root()
        self.model = model if model is not None else StubModel()
        self.encoder = encoder
        self.actors = ActorResolver()
        self.profiles = profiles
        self.store = store

    def run(self, question_id: str, strategy_name: str = "hybrid") -> dict:
        question = self._question(question_id)
        actor = self._actor(str(question.get("actor_id") or ""))
        store = self.store if self.store is not None else Store()
        if self.store is not None:
            store.reset()
        events = EventLog(store)
        gates = GateChain(AccessGate(), ApprovalGate(), events)
        records = ClientRecords(
            gates,
            root=self.root,
            allowed_versions=list(question.get("context_versions") or []),
        )
        strategy = strategy_from_name(
            strategy_name,
            encoder=self.encoder,
            model=self.model,
            records=records,
            profiles=self.profiles,
        )
        return strategy.investigate(question, actor)

    def _question(self, question_id: str) -> dict:
        path = self.root / "research" / "questions.jsonl"
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("question_id") == question_id:
                return row
        raise FileNotFoundError(f"question not found: {question_id}")

    def _actor(self, actor_id: str):
        path = self.root / "story" / "characters.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for raw in data.get("characters") or []:
            if raw.get("actor_id") == actor_id:
                return self.actors.resolve(raw)
        raise ValueError(f"unknown actor: {actor_id}")


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: python -m docket.adapters.research <question_id> [strategy]", file=sys.stderr)
        raise SystemExit(1)
    question_id = sys.argv[1]
    strategy = sys.argv[2] if len(sys.argv) > 2 else "hybrid"
    encoder = None
    try:
        encoder = Encoder()
        encoder.encode("encoder warmup")
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    model = None
    try:
        from docket.providers.hosted import HostedModel

        model = HostedModel()
    except RuntimeError:
        model = StubModel()
    result = ResearchRunner(model=model, encoder=encoder).run(question_id, strategy)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
