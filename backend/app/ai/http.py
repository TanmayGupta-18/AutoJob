"""Shared HTTP helper: timeouts, bounded retries with backoff, and safe error mapping."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import httpx

from app.ai.errors import AIProviderError

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
MAX_BACKOFF_SECONDS = 8.0


def post_json_with_retries(
    client: httpx.Client,
    url: str,
    *,
    provider: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    max_retries: int,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """POST JSON and return the decoded body.

    Retries timeouts, connection errors, 429 and 5xx with exponential backoff (honouring
    ``Retry-After``). Other 4xx responses fail immediately. Error messages never include
    request headers/bodies, so credentials and resume content cannot leak into logs.
    """
    last_error: AIProviderError | None = None
    for attempt in range(max_retries + 1):
        retry_after: float | None = None
        try:
            response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException:
            last_error = AIProviderError("request timed out", provider=provider, retryable=True)
        except httpx.TransportError as exc:
            last_error = AIProviderError(
                f"network error ({type(exc).__name__})", provider=provider, retryable=True
            )
        else:
            if response.status_code < 400:
                try:
                    body = response.json()
                except ValueError as exc:
                    raise AIProviderError(
                        "response was not valid JSON", provider=provider, retryable=False
                    ) from exc
                if not isinstance(body, dict):
                    raise AIProviderError("unexpected response shape", provider=provider)
                return body
            retryable = response.status_code in RETRYABLE_STATUS
            last_error = AIProviderError(
                f"HTTP {response.status_code}", provider=provider, retryable=retryable
            )
            if response.status_code == 429:
                last_error.rate_limited = True  # type: ignore[attr-defined]
            if not retryable:
                raise last_error
            header = response.headers.get("retry-after")
            if header:
                try:
                    retry_after = float(header)
                except ValueError:
                    retry_after = None
        if attempt >= max_retries:
            break
        delay = retry_after if retry_after is not None else (0.5 * (2**attempt) + random.random() * 0.25)
        delay = min(delay, MAX_BACKOFF_SECONDS)
        logger.warning(
            "AI provider call failed; retrying",
            extra={"provider": provider, "attempt": attempt + 1, "delay_s": round(delay, 2)},
        )
        sleep(delay)
    assert last_error is not None
    raise last_error
