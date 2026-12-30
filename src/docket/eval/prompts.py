"""Eval-facing prompt helpers over the registry."""

from docket.state.prompts import PromptRegistry


def load_prompt(name: str) -> str:
    return PromptRegistry().active(name).text
