"""Provider-level exceptions shared by LLM and embedding integrations.

Kept free of FastAPI/SQLAlchemy imports so the AI layer stays modular and replaceable.
"""

from __future__ import annotations


class AIProviderError(Exception):
    """A single provider call failed. ``retryable`` hints whether another attempt may succeed."""

    def __init__(self, message: str, *, provider: str = "unknown", retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class ProviderNotConfigured(AIProviderError):
    """Credentials for the provider are absent."""

    def __init__(self, provider: str) -> None:
        super().__init__(f"{provider} is not configured.", provider=provider, retryable=False)


class AIUnavailableError(Exception):
    """Every configured provider failed (or none are configured)."""

    def __init__(self, message: str, *, attempts: list[str] | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []
