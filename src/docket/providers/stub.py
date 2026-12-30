"""Offline test double. Replies are placeholders, not legal text."""

from __future__ import annotations

import hashlib

from docket.models.core import ModelReply

STUB_MODEL_NAME = "stub"
PLACEHOLDER_PREFIX = "[stub:test-double]"


class StubModel:
    """Deterministic by prompt hash. Used in tests and smoke runs only."""

    def complete(self, prompt: str, **opts: object) -> ModelReply:
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        # Token counts come from the digest so the same prompt always reports the same usage.
        input_tokens = (int(digest[:8], 16) % 50) + 1
        output_tokens = (int(digest[8:16], 16) % 20) + 1
        text = f"{PLACEHOLDER_PREFIX} reply for digest {digest[:12]}"
        return ModelReply(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=STUB_MODEL_NAME,
        )
