"""FastAPI dependency injection helpers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db

DBSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


# ---- AI toolkit (LLM fallback chain + embeddings), cached so the embedding cache survives requests
from app.ai.orchestrator.factory import AIToolkit, build_ai_toolkit  # noqa: E402

_TOOLKITS: dict[tuple, AIToolkit] = {}


def get_ai_toolkit(settings: AppSettings) -> AIToolkit:
    key = (
        settings.GROQ_MODEL, settings.GROQ_BASE_URL, settings.OPENROUTER_MODEL, settings.OPENROUTER_BASE_URL,
        settings.CLOUDFLARE_EMBEDDING_MODEL, settings.CLOUDFLARE_ACCOUNT_ID,
        settings.AI_REQUEST_TIMEOUT_SECONDS, settings.AI_MAX_RETRIES,
        hash((settings.secret("GROQ_API_KEY"), settings.secret("OPENROUTER_API_KEY"),
              settings.secret("CLOUDFLARE_API_TOKEN"))),
    )
    if key not in _TOOLKITS:
        _TOOLKITS.clear()
        _TOOLKITS[key] = build_ai_toolkit(settings)
    return _TOOLKITS[key]


AIToolkitDep = Annotated[AIToolkit, Depends(get_ai_toolkit)]
