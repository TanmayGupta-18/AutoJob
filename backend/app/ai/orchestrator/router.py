
"""Ordered LLM fallback: try each configured provider; move on when one fails."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any

from app.ai.errors import AIProviderError, AIUnavailableError
from app.ai.providers.llm import LLMProvider

logger = logging.getLogger(__name__)


class LLMRouter:
    """Primary/fallback chain with explicit provider-attempt logging."""

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        self.providers = list(providers)

    @property
    def is_available(self) -> bool:
        return any(p.is_configured for p in self.providers)

    @property
    def configured_names(self) -> list[str]:
        return [p.name for p in self.providers if p.is_configured]

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        validate: Callable[[dict[str, Any]], Any] | None = None,
        max_tokens: int = 2048,
    ) -> tuple[Any, str]:
        """Return (validated_result_or_dict, provider_name)."""
        attempts: list[str] = []

        for provider in self.providers:
            if not provider.is_configured:
                logger.info("LLM provider skipped: not configured",
                            extra={"provider": provider.name})
                continue

            logger.info("LLM provider attempt started",
                        extra={"provider": provider.name})

            try:
                raw = provider.complete_json(
                    system=system,
                    user=user,
                    max_tokens=max_tokens,
                )
                result = validate(raw) if validate else raw

                logger.info("LLM provider attempt succeeded",
                            extra={"provider": provider.name})

                return result, provider.name

            except AIProviderError as exc:
                attempts.append(f"{provider.name}: {exc}")
                logger.warning(
                    "LLM provider attempt failed",
                    extra={"provider": provider.name, "error": str(exc)},
                )

            except (ValueError, TypeError, KeyError) as exc:
                attempts.append(
                    f"{provider.name}: invalid output ({type(exc).__name__}: {exc})"
                )
                logger.warning(
                    "LLM provider returned invalid output",
                    extra={"provider": provider.name, "error": str(exc)},
                )

        if not attempts:
            raise AIUnavailableError(
                "No LLM provider is configured.",
                attempts=[],
            )

        logger.error("All configured LLM providers failed",
                     extra={"attempts": attempts})

        raise AIUnavailableError(
            "All LLM providers failed.",
            attempts=attempts,
        )
