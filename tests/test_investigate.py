from pathlib import Path

from docket.adapters.research import ResearchRunner

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = (
    ROOT
    / "VAIDH_Agentic_AI_Assignment"
    / "VAIDH_Agentic_AI_Data_230"
    / "research"
    / "reference_evidence.json"
)


def test_research_runner_does_not_open_reference(monkeypatch):
    opened: list[str] = []
    original = Path.read_text

    def tracked(self: Path, *args, **kwargs):
        opened.append(str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked)
    result = ResearchRunner().run("R01", "hybrid")
    assert result["question_id"] == "R01"
    assert result["strategy"] == "HybridRetrievalVerified"
    assert result["challenge"]["trusted"] is False
    assert all("reference_evidence.json" not in path for path in opened)
    assert REFERENCE.is_file()


def test_all_strategies_run_on_r02():
    runner = ResearchRunner()
    for name, expected in (
        ("hybrid", "HybridRetrievalVerified"),
        ("unit", "UnitAssistedVerified"),
        ("iterative", "IterativeContradictionVerified"),
    ):
        result = runner.run("R02", name)
        assert result["strategy"] == expected
        assert result["question_id"] == "R02"
        assert "findings" in result
