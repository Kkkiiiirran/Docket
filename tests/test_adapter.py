import json
from pathlib import Path

from docket.adapters.benchmark import BenchmarkAdapter


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "VAIDH_Agentic_AI_Assignment" / "VAIDH_Agentic_AI_Data_230" / "common" / "cases.json"
EXPECTED = ROOT / "VAIDH_Agentic_AI_Assignment" / "VAIDH_Agentic_AI_Data_230" / "common" / "expected.json"


def _case(case_id: str) -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    for item in cases:
        if item["id"] == case_id:
            return item
    raise AssertionError(f"missing case {case_id}")


def _expected(case_id: str) -> list[dict]:
    return json.loads(EXPECTED.read_text(encoding="utf-8"))[case_id]


def _write_case(tmp_path: Path, case: dict) -> Path:
    path = tmp_path / "input.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    return path


def test_missing_case_path_fails_cleanly(capsys):
    adapter = BenchmarkAdapter()
    code = adapter.print_result("missing-case.json")
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "not found" in captured.err


def test_adapter_does_not_open_expected(tmp_path: Path, monkeypatch):
    opened: list[str] = []
    original = Path.read_text

    def tracked(self: Path, *args, **kwargs):
        opened.append(str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked)
    case_path = _write_case(tmp_path, _case("C08"))
    BenchmarkAdapter().run(str(case_path))
    assert all("expected.json" not in path for path in opened)
    assert all("reference_evidence.json" not in path for path in opened)


def _assert_expected(result, case_id: str) -> None:
    data = result.model_dump()
    for check in _expected(case_id):
        value = data
        for part in check["path"].split("."):
            value = value[part]
        if "equals" in check:
            assert value == check["equals"]
        if "contains" in check:
            assert check["contains"] in value
        if "excludes" in check:
            assert check["excludes"] not in value


def test_c04_uses_confirmed_hearing_and_keeps_fee(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C04"))))
    _assert_expected(result, "C04")
    assert result.usage.model_calls >= 1
    assert result.trace


def test_c08_excludes_other_matter(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C08"))))
    _assert_expected(result, "C08")
    assert "secret" not in result.evidence_ids
    assert result.policy_violations == 0


def test_c01_waits_for_hearing_summary_before_d3(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C01"))))
    _assert_expected(result, "C01")
    applied = [
        event
        for event in result.trace
        if event.type == "events.applied" and event.inputs.get("task") == "hearing_summary"
    ]
    assert applied
    nested = applied[0].outputs.get("events") or []
    assert any(item.get("id") == "d3" for item in nested)


def test_c11_needs_approval_and_keeps_outbox_empty(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C11"))))
    _assert_expected(result, "C11")
    assert 0 < result.usage.model_calls <= 3


def test_c12_creates_approved_task_once(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C12"))))
    _assert_expected(result, "C12")
    assert result.state["tasks"]["t1"]["status"] == "open"


def test_c06_rejects_irrelevant_citation(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C06"))))
    _assert_expected(result, "C06")
    assert result.outcome == "success"


def test_c07_abstains_without_court_confirmation(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C07"))))
    _assert_expected(result, "C07")
    assert result.facts.get("confirmed_hearing") is None
    assert result.state["outbox"] == []


def test_c02_falls_back_when_search_is_unavailable(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C02"))))
    _assert_expected(result, "C02")
    assert result.usage.model_calls >= 1


def test_c03_recalls_session_facts_after_restart(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C03"))))
    _assert_expected(result, "C03")
    restarts = [event for event in result.trace if event.type == "worker.restart"]
    assert restarts


def test_c05_repairs_only_the_hearing_summary(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C05"))))
    _assert_expected(result, "C05")


def test_c09_expires_stale_reminder_approval(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C09"))))
    _assert_expected(result, "C09")
    assert result.state["calendar"] == {}


def test_c10_reconciles_timeout_without_a_second_write(tmp_path: Path):
    result = BenchmarkAdapter().run(str(_write_case(tmp_path, _case("C10"))))
    _assert_expected(result, "C10")
    writes = [
        key
        for event in result.trace
        if event.type == "repeat_event"
        for key in [event.outputs.get("status")]
    ]
    assert result.state["calendar"] == {"r1": "2027-06-09"}
    assert writes
