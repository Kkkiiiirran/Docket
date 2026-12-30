"""Prompt registry. Instruction text is stored by version, not by case answer."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from docket.models.core import PromptVersion

ROOT = Path(__file__).resolve().parents[3]
PROMPT_DIR = ROOT / "eval" / "prompts"


class PromptRegistry:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or PROMPT_DIR

    def get(self, name: str) -> PromptVersion:
        path = self.folder / f"{name}.txt"
        if not path.is_file():
            raise FileNotFoundError(f"prompt version not found: {name}")
        text = path.read_text(encoding="utf-8").strip()
        return PromptVersion(
            id=name,
            name=name,
            text=text,
            content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            active_from=datetime.now(timezone.utc),
            run_id=None,
        )

    def save(self, name: str, text: str) -> PromptVersion:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name}.txt"
        path.write_text(text.strip() + "\n", encoding="utf-8")
        return self.get(name)

    def active(self, name: str | None = None) -> PromptVersion:
        chosen = name or "static"
        try:
            return self.get(chosen)
        except FileNotFoundError:
            return PromptVersion(
                id="static",
                name="static",
                text="Use only permitted sources. Do not invent facts.",
                content_hash="fallback",
                active_from=datetime.now(timezone.utc),
                run_id=None,
            )
