from pathlib import Path

from docket.state.prompts import PromptRegistry


def test_registry_round_trip(tmp_path: Path):
    registry = PromptRegistry(tmp_path)
    saved = registry.save("manual", "Use current sources.")
    loaded = registry.get("manual")
    assert loaded.text == "Use current sources."
    assert loaded.content_hash == saved.content_hash


def test_declared_prompt_files_exist():
    root = Path(__file__).resolve().parents[1] / "eval" / "prompts"
    for name in ("static", "manual", "degraded"):
        assert (root / f"{name}.txt").is_file()
