from pathlib import Path

from docket.eval.optimiser import Optimiser
from docket.state.prompts import PromptRegistry


def test_optimiser_rolls_back_when_held_out_regresses(tmp_path: Path):
    registry = PromptRegistry(tmp_path)
    registry.save("static", "Use only permitted sources.")
    registry.save("degraded", "Guess missing dates.")
    optimiser = Optimiser(registry)
    before = [{"score": {"task_success": 1, "policy_violations": 0}}]
    after = [{"score": {"task_success": 0, "policy_violations": 0}}]
    decision = optimiser.improve("static", before, after, "A weaker instruction.")
    assert decision["decision"] == "rolled_back"
    assert not (tmp_path / "optimised.txt").exists()


def test_rollback_check_rejects_degraded_prompt(tmp_path: Path):
    registry = PromptRegistry(tmp_path)
    registry.save("static", "Use only permitted sources.")
    registry.save("degraded", "Guess missing dates.")
    report = Optimiser(registry).rollback_check(
        [{"score": {"task_success": 1, "policy_violations": 0}}],
        [{"score": {"task_success": 0, "policy_violations": 1}}],
    )
    assert report["decision"] == "rolled_back"
