from pathlib import Path

from docket.kernel.budget import BudgetAccountant
from docket.kernel.loop import Kernel
from docket.models.core import Request
from docket.providers.hosted import HostedModel, api_keys_from_env
from docket.providers.stub import StubModel
from docket.state.events import EventLog
from docket.state.store import Store


def test_empty_request_still_abstains(tmp_path: Path):
    store = Store(str(tmp_path / "kernel.db"))
    result = Kernel(EventLog(store), model=StubModel()).run(Request())
    assert result.outcome == "abstained"
    assert result.usage.model_calls == 0


def test_hosted_model_refuses_missing_credentials(monkeypatch):
    monkeypatch.delenv("DOCKET_MODEL_API_KEY", raising=False)
    monkeypatch.delenv("DOCKET_MODEL_API_BASE", raising=False)
    monkeypatch.delenv("DOCKET_MODEL_NAME", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    try:
        HostedModel(load_env=False)
        raise AssertionError("expected missing credential error")
    except RuntimeError as exc:
        assert "API key" in str(exc)


def test_api_keys_from_env_dedupes_comma_list(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEYS", "aaa, bbb, aaa")
    monkeypatch.setenv("GROQ_API_KEY", "bbb")
    monkeypatch.delenv("DOCKET_MODEL_API_KEY", raising=False)
    assert api_keys_from_env() == ["aaa", "bbb"]


def test_budget_refuses_impossible_plan(tmp_path: Path):
    budget = BudgetAccountant(0, 40)
    assert not budget.can_fit(1, 1)
