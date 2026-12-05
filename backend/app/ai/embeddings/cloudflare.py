"""Cloudflare Workers AI embeddings (BGE-M3) with batching, timeouts and retries."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Protocol, runtime_checkable

import httpx

from app.ai.errors import AIProviderError, ProviderNotConfigured
from app.ai.http import post_json_with_retries

MAX_INPUT_CHARS = 2000
BATCH_SIZE = 32


@runtime_checkable
class EmbeddingProvider(Protocol):
    name: str
    model: str

    @property
    def is_configured(self) -> bool: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class CloudflareEmbeddingProvider:
    name = "cloudflare"

    def __init__(
        self,
        *,
        account_id: str | None,
        api_token: str | None,
        model: str = "@cf/baai/bge-m3",
        base_url: str = "https://api.cloudflare.com/client/v4",
        timeout: float = 30.0,
        max_retries: int = 2,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._account_id = account_id
        self._api_token = api_token
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._max_retries = max_retries
        self._client = client or httpx.Client(timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)))
        self._sleep = sleep

    @property
    def is_configured(self) -> bool:
        return bool(self._account_id and self._api_token)

    def __repr__(self) -> str:
        return f"<CloudflareEmbeddingProvider model={self.model!r} configured={self.is_configured}>"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not self.is_configured:
            raise ProviderNotConfigured(self.name)
        cleaned = [(t or "").strip()[:MAX_INPUT_CHARS] or "." for t in texts]
        vectors: list[list[float]] = []
        url = f"{self._base_url}/accounts/{self._account_id}/ai/run/{self.model}"
        headers = {"Authorization": f"Bearer {self._api_token}", "Content-Type": "application/json"}
        for start in range(0, len(cleaned), BATCH_SIZE):
            chunk = cleaned[start : start + BATCH_SIZE]
            body = post_json_with_retries(
                self._client,
                url,
                provider=self.name,
                headers=headers,
                payload={"text": chunk},
                max_retries=self._max_retries,
                sleep=self._sleep,
            )
            if body.get("success") is False:
                raise AIProviderError("embedding request reported failure", provider=self.name)
            vectors.extend(self._extract(body, expected=len(chunk)))
        return vectors

    def _extract(self, body: dict, *, expected: int) -> list[list[float]]:
        result = body.get("result", body)
        data = result.get("data") if isinstance(result, dict) else result
        if (
            not isinstance(data, list)
            or len(data) != expected
            or not all(isinstance(v, list) and v for v in data)
        ):
            raise AIProviderError("unexpected embedding response shape", provider=self.name)
        try:
            vectors = [[float(x) for x in v] for v in data]
        except (TypeError, ValueError) as exc:
            raise AIProviderError("non-numeric embedding values", provider=self.name) from exc
        if len({len(v) for v in vectors}) != 1:
            raise AIProviderError("inconsistent embedding dimensions", provider=self.name)
        return vectors
