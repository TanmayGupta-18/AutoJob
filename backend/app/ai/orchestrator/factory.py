"""Build the AI toolkit (LLM router + embeddings) from application settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.ai.embeddings.cloudflare import CloudflareEmbeddingProvider
from app.ai.embeddings.similarity import EmbeddingService
from app.ai.orchestrator.router import LLMRouter
from app.ai.providers.llm import GroqProvider, OpenRouterProvider


@dataclass
class AIToolkit:
    llm: LLMRouter
    embeddings: EmbeddingService

    def status(self) -> dict[str, Any]:
        """Booleans/names only. Never includes credentials."""
        by_name = {p.name: p.is_configured for p in self.llm.providers}
        return {
            "groq_configured": by_name.get("groq", False),
            "openrouter_configured": by_name.get("openrouter", False),
            "embeddings_configured": self.embeddings.is_configured,
            "embedding_model": self.embeddings.model,
            "llm_available": self.llm.is_available,
        }


def build_ai_toolkit(settings: Any) -> AIToolkit:
    timeout = settings.AI_REQUEST_TIMEOUT_SECONDS
    retries = settings.AI_MAX_RETRIES
    llm_retries = settings.AI_LLM_MAX_RETRIES
    groq = GroqProvider(
        api_key=settings.secret("GROQ_API_KEY"),
        model=settings.GROQ_MODEL,
        base_url=settings.GROQ_BASE_URL,
        timeout=timeout,
        max_retries=llm_retries,
    )
    openrouter = OpenRouterProvider(
        api_key=settings.secret("OPENROUTER_API_KEY"),
        model=settings.OPENROUTER_MODEL,
        base_url=settings.OPENROUTER_BASE_URL,
        timeout=timeout,
        max_retries=llm_retries,
        extra_headers={"X-Title": settings.APP_NAME},
    )
    cloudflare = CloudflareEmbeddingProvider(
        account_id=settings.CLOUDFLARE_ACCOUNT_ID,
        api_token=settings.secret("CLOUDFLARE_API_TOKEN"),
        model=settings.CLOUDFLARE_EMBEDDING_MODEL,
        base_url=settings.CLOUDFLARE_API_BASE_URL,
        timeout=timeout,
        max_retries=retries,
    )
    return AIToolkit(llm=LLMRouter([groq, openrouter]), embeddings=EmbeddingService(cloudflare))
