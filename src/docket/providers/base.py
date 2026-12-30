"""Model provider contract. Drivers live beside this protocol."""

from typing import Protocol

from docket.models.core import ModelReply


class ModelProvider(Protocol):
    def complete(self, prompt: str, **opts: object) -> ModelReply: ...
