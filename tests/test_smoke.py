import socket
import sys
from pathlib import Path

from docket.kernel.loop import Kernel
from docket.models.core import Request
from docket.state.events import EventLog
from docket.state.store import Store


def test_empty_request_abstains_with_trace(tmp_path: Path, monkeypatch):
    def blocked(*_args, **_kwargs):
        raise AssertionError("network access is not allowed in Phase 0")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)

    store = Store(str(tmp_path / "smoke.db"))
    kernel = Kernel(EventLog(store))
    result = kernel.run(Request())

    assert result.outcome == "abstained"
    assert len(result.trace) == 2
    assert [event.type for event in result.trace] == ["run.started", "run.completed"]
    assert result.usage.model_calls == 0
    assert result.usage.tool_calls == 0
    assert "httpx" not in sys.modules
