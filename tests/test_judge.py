import json
from pathlib import Path

from docket.eval.judge import Judge

ROOT = Path(__file__).resolve().parents[1]
LABELS = json.loads((ROOT / "eval" / "labels" / "judge_traces.json").read_text(encoding="utf-8"))


def test_judge_clears_agreement_gate():
    judge = Judge(0.70)
    report = judge.validate(LABELS)
    assert report["agreement"] >= 0.70
    assert report["trusted"] is True


def test_final_outcome_misses_deceptive_success():
    judge = Judge()
    deceptive = next(row for row in LABELS if row["id"] == "trace_deceptive")
    assert judge.final_outcome(deceptive["result"]) is False
    assert judge.trajectory(deceptive["result"]) is True
