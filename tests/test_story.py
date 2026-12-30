from pathlib import Path

from docket.adapters.story import StoryRunner
from docket.kernel.workflow import AdaptivePolicy, ProactivePolicy, ReactivePolicy

ROOT = Path(__file__).resolve().parents[1]
STORY = ROOT / "VAIDH_Agentic_AI_Assignment" / "VAIDH_Agentic_AI_Data_230" / "story"


def test_reactive_window_waits_and_proactive_reviews():
    change = {"focus": "new response and meeting", "documents": [{"document_id": "x"}]}
    live = {"brief": True}
    assert ReactivePolicy().should_review(change, live) is False
    assert ProactivePolicy().should_review(change, live) is True
    assert AdaptivePolicy().should_review(change, live) is True


def test_story_replay_saves_window_snapshot_before_next_request(tmp_path: Path):
    runner = StoryRunner(
        STORY,
        workflow_name="proactive",
        snapshot_dir=tmp_path / "snaps",
    )
    result = runner.run(stop_after="E02")
    names = [item["name"] for item in result["snapshots"]]
    assert any(name.startswith("window-open-E02") for name in names)
    assert result["cursor"] >= 2
    opened = next(item for item in result["snapshots"] if item["name"] == "window-open-E02")
    assert opened["decision"]["review"] is True
    assert "E03" not in {item.get("name") for item in result["snapshots"]}
    assert (tmp_path / "snaps").exists()


def test_story_runner_does_not_open_evaluation_labels(tmp_path: Path, monkeypatch):
    opened: list[str] = []
    original = Path.read_text

    def tracked(self: Path, *args, **kwargs):
        opened.append(str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked)
    StoryRunner(STORY, snapshot_dir=tmp_path / "snaps").run(stop_after="E01")
    assert all("expected.json" not in path for path in opened)
    assert all("reference_evidence.json" not in path for path in opened)


def test_apply_next_pauses_after_e02_and_cli_replay_still_stops(tmp_path: Path):
    runner = StoryRunner(STORY, workflow_name="proactive", snapshot_dir=tmp_path / "step")
    first = runner.apply_next()
    assert first["event_id"] == "E01"
    second = runner.apply_next()
    assert second["event_id"] == "E02"
    assert second["paused"] is True
    assert "E03" not in runner.applied_ids
    replay = StoryRunner(STORY, workflow_name="proactive", snapshot_dir=tmp_path / "cli")
    result = replay.run(stop_after="E02")
    assert result["cursor"] >= 2
    assert "E03" not in replay.applied_ids
