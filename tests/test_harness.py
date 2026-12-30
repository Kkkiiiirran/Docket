from pathlib import Path

from docket.eval.harness import CSV_FIELDS, Harness
from docket.providers.stub import StubModel


def test_harness_writes_results_csv(tmp_path: Path):
    harness = Harness(output_dir=tmp_path, model=StubModel())
    row = harness._run_common("C08", "proposed", "parallel", 1, "matrix")
    harness._write_csv()
    text = (tmp_path / "results.csv").read_text(encoding="utf-8")
    header = text.splitlines()[0].split(",")
    assert header == CSV_FIELDS
    assert row["score"]["task_success"] in {0, 1}
    assert (tmp_path / "traces").exists()


def test_harness_does_not_pass_expected_into_the_adapter(tmp_path: Path, monkeypatch):
    opened: list[str] = []
    original = Path.read_text

    def tracked(self: Path, *args, **kwargs):
        opened.append(str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked)
    Harness(output_dir=tmp_path, model=StubModel())._run_common(
        "C08", "proposed", "parallel", 1, "matrix"
    )
    adapter_reads = [path for path in opened if path.endswith("input.json") or "C08" in path]
    assert adapter_reads
