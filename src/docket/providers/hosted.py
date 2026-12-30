"""OpenAI-compatible hosted model. Groq is the current live driver."""

from __future__ import annotations

import os
import time
from pathlib import Path

GROQ_BASE = "https://api.groq.com/openai/v1"


def api_keys_from_env() -> list[str]:
    keys: list[str] = []
    for raw in (
        os.environ.get("GROQ_API_KEYS") or "",
        os.environ.get("GROQ_API_KEY") or "",
        os.environ.get("DOCKET_MODEL_API_KEY") or "",
    ):
        for part in raw.replace(";", ",").split(","):
            key = part.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


def load_env_file(path: Path | None = None) -> None:
    candidates = []
    if path is not None:
        candidates.append(path)
    else:
        candidates.append(Path(".env"))
        here = Path(__file__).resolve()
        for parent in here.parents:
            candidates.append(parent / ".env")
            if parent.name == "Vaidh" or (parent / "pyproject.toml").is_file():
                break
    seen: set[Path] = set()
    for env_path in candidates:
        resolved = env_path.resolve() if env_path.exists() else env_path
        if resolved in seen or not env_path.is_file():
            continue
        seen.add(resolved)
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


class HostedModel:
    """Calls an OpenAI-compatible chat endpoint. Refuses to run without a key."""

    def __init__(self, load_env: bool = True) -> None:
        if load_env:
            load_env_file()
        self.api_keys = api_keys_from_env()
        self.api_key = self.api_keys[0] if self.api_keys else ""
        self._key_index = 0
        groq_keys = bool(os.environ.get("GROQ_API_KEY") or os.environ.get("GROQ_API_KEYS"))
        self.base = os.environ.get("DOCKET_MODEL_API_BASE") or (
            GROQ_BASE if groq_keys else ""
        )
        self.model = (
            os.environ.get("DOCKET_MODEL_NAME")
            or os.environ.get("GROQ_MODEL")
            or ""
        )
        if not self.api_key or not self.base or not self.model:
            raise RuntimeError(
                "Hosted model needs an API key, base URL, and model name. "
                "Set GROQ_API_KEY or GROQ_API_KEYS, plus GROQ_MODEL, or the DOCKET_MODEL_* variables."
            )
        self.last_calls = 0
        self.temperature = float(os.environ.get("DOCKET_TEMPERATURE") or 0)

    def _next_key(self) -> str:
        self._key_index = (self._key_index + 1) % len(self.api_keys)
        self.api_key = self.api_keys[self._key_index]
        return self.api_key

    def complete(self, prompt: str, **opts: object):
        import httpx

        from docket.models.core import ModelReply

        url = self.base.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": float(opts.get("temperature", self.temperature)),
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        timeout = float(opts.get("timeout", 60))
        response = None
        self.last_calls = 0
        for attempt in range(20):
            headers["Authorization"] = f"Bearer {self.api_key}"
            response = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            self.last_calls += 1
            if response.status_code != 429:
                break
            # Rate limits are transient. Each attempt is still a model call.
            # Another key is tried immediately. A wait runs only after every key is refused.
            more_keys = len(self.api_keys) > 1
            if more_keys:
                self._next_key()
            wrapped = (attempt + 1) % max(1, len(self.api_keys)) == 0
            if not more_keys or wrapped:
                retry_after = response.headers.get("retry-after")
                try:
                    hinted = float(retry_after) if retry_after else 0
                except ValueError:
                    hinted = 0
                wait = min(120, max(hinted, 15 * (attempt + 1)))
                time.sleep(wait)
        if response is None:
            raise RuntimeError("hosted model returned no response")
        response.raise_for_status()
        body = response.json()
        text = body["choices"][0]["message"]["content"]
        usage = body.get("usage") or {}
        return ModelReply(
            text=text or "",
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            model=str(body.get("model") or self.model),
        )
