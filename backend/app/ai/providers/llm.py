"""LLM providers (Groq primary, OpenRouter fallback) behind one small interface.

Both vendors expose OpenAI-compatible chat-completions endpoints, so a single client class
is parameterised per vendor. Adding another vendor means adding a subclass here and
registering it in ``app.ai.orchestrator.factory``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

import httpx

from app.ai.errors import AIProviderError, ProviderNotConfigured
from app.ai.http import post_json_with_retries


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    @property
    def is_configured(self) -> bool: ...

    def complete_json(
        self, *, system: str, user: str, max_tokens: int = 2048, temperature: float = 0.0
    ) -> dict[str, Any]: ...


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(text: str, *, provider: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating code fences and leading prose."""
    cleaned = _FENCE.sub("", (text or "").strip()).strip()
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise AIProviderError("model did not return a JSON object", provider=provider, retryable=False)


class OpenAICompatibleProvider:
    """Chat-completions client with JSON mode, timeouts and bounded retries."""

    name = "openai-compatible"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout: float = 30.0,
        max_retries: int = 2,
        extra_headers: dict[str, str] | None = None,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._max_retries = max_retries
        self._extra_headers = extra_headers or {}
        self._client = client or httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)))
        self._sleep = sleep

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def __repr__(self) -> str:  # never expose the key
        return f"<{type(self).__name__} model={self.model!r} configured={self.is_configured}>"

    def complete_json(
        self, *, system: str, user: str, max_tokens: int = 2048, temperature: float = 0.0
    ) -> dict[str, Any]:
        if not self._api_key:
            raise ProviderNotConfigured(self.name)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        body = post_json_with_retries(
            self._client,
            f"{self._base_url}/chat/completions",
            provider=self.name,
            headers=headers,
            payload=payload,
            max_retries=self._max_retries,
            sleep=self._sleep,
        )
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("unexpected completion shape", provider=self.name) from exc
        return parse_json_object(content, provider=self.name)


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"
