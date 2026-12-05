"""Centralized configuration management and startup environment validation."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(RuntimeError):
    """Raised when required environment variables are missing or invalid."""


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "AI Job Assistant"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    APP_DEBUG: bool = False
    APP_SECRET_KEY: str = Field(
        ...,
        description="Required application secret key for signing/session primitives.",
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    DATABASE_URL: str = Field(
        ...,
        description="PostgreSQL SQLAlchemy connection URL (e.g. postgresql+psycopg://...).",
    )

    FRONTEND_URL: str = "http://localhost:5173"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:5173"

    STORAGE_PATH: Path = Path("./storage")
    MAX_RESUME_UPLOAD_BYTES: int = Field(default=10 * 1024 * 1024, gt=0, le=100 * 1024 * 1024)
    API_V1_PREFIX: str = "/api/v1"

    # Embedding configuration: intentionally unset until an embedding model is chosen in Phase 2.
    EMBEDDING_MODEL_NAME: str | None = None
    EMBEDDING_DIMENSION: int | None = None

    # Job discovery providers (optional; unconfigured providers are skipped at runtime)
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
    ADZUNA_COUNTRY: str = "in"
    GREENHOUSE_BOARD_TOKENS: str = ""  # comma-separated public board tokens
    LEVER_COMPANY_SITES: str = ""  # comma-separated Lever site slugs
    # Display-name registries: "token=Display Name,other=Other Co" (never show raw tokens as verified names)
    GREENHOUSE_COMPANY_NAMES: str = ""
    LEVER_COMPANY_NAMES: str = ""
    JOB_HTTP_TIMEOUT_SECONDS: float = 15.0
    JOB_SEARCH_DEFAULT_RESULTS_PER_PAGE: int = 20
    JOB_SEARCH_MAX_RESULTS_PER_PAGE: int = 50
    JD_MAX_RESPONSE_BYTES: int = 2_000_000
    JD_MAX_REDIRECTS: int = 5

    # AI providers (all optional; unconfigured providers are skipped at runtime).
    # Credentials come only from the environment and are never logged or returned by the API.
    GROQ_API_KEY: SecretStr | None = None
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    OPENROUTER_API_KEY: SecretStr | None = None
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct"
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    CLOUDFLARE_ACCOUNT_ID: str | None = None
    CLOUDFLARE_API_TOKEN: SecretStr | None = None
    CLOUDFLARE_EMBEDDING_MODEL: str = "@cf/baai/bge-m3"
    CLOUDFLARE_API_BASE_URL: str = "https://api.cloudflare.com/client/v4"
    AI_REQUEST_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0, le=300)
    # General retries, primarily for embeddings.
    AI_MAX_RETRIES: int = Field(default=2, ge=0, le=6)
    # LLM calls should fail over quickly instead of repeatedly hitting rate limits.
    AI_LLM_MAX_RETRIES: int = Field(default=0, ge=0, le=3)

    # Job matching thresholds (cosine similarity on BGE-M3 embeddings).
    MATCH_SEMANTIC_MATCH_THRESHOLD: float = Field(default=0.82, ge=0, le=1)
    MATCH_SEMANTIC_PARTIAL_THRESHOLD: float = Field(default=0.68, ge=0, le=1)
    MATCH_SEMANTIC_LOW_THRESHOLD: float = Field(default=0.50, ge=0, le=1)
    MATCH_MAX_LLM_JUDGE_ITEMS: int = Field(default=12, ge=0, le=40)

    @field_validator("GROQ_API_KEY", "OPENROUTER_API_KEY", "CLOUDFLARE_API_TOKEN", mode="before")
    @classmethod
    def blank_secret_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("CLOUDFLARE_ACCOUNT_ID", mode="before")
    @classmethod
    def blank_account_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def secret(self, name: str) -> str | None:
        """Return the plain value of a SecretStr setting, or None when unset."""
        value = getattr(self, name, None)
        return value.get_secret_value().strip() or None if value is not None else None

    @field_validator("APP_SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "APP_SECRET_KEY must not be empty. Set a non-empty secret in .env."
            )
        if cleaned == "change-me-to-a-secure-random-string-in-production":
            # Allowed in local dev/test for convenience, forbidden in staging/production via model check if needed.
            return cleaned
        return cleaned

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty.")
        if not cleaned.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError(
                "DATABASE_URL must be a PostgreSQL connection URL "
                "(e.g. postgresql+psycopg://user:password@host:5432/job_assistant)."
            )
        return cleaned

    @field_validator("EMBEDDING_DIMENSION", mode="before")
    @classmethod
    def validate_embedding_dimension(cls, value: object) -> int | None:
        if value is None or value == "":
            return None
        parsed = int(value)  # type: ignore[arg-type]
        if parsed <= 0:
            raise ValueError("EMBEDDING_DIMENSION must be a positive integer.")
        return parsed

    @field_validator("EMBEDDING_MODEL_NAME", mode="before")
    @classmethod
    def normalize_optional_str(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        return origins

    @property
    def greenhouse_board_token_list(self) -> list[str]:
        return [t.strip() for t in self.GREENHOUSE_BOARD_TOKENS.split(",") if t.strip()]

    @property
    def lever_company_site_list(self) -> list[str]:
        return [s.strip() for s in self.LEVER_COMPANY_SITES.split(",") if s.strip()]

    @staticmethod
    def _parse_name_registry(raw: str) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for part in (raw or "").split(","):
            part = part.strip()
            if not part or "=" not in part:
                continue
            key, value = part.split("=", 1)
            key, value = key.strip(), value.strip()
            if key and value:
                mapping[key] = value
        return mapping

    @property
    def greenhouse_company_name_map(self) -> dict[str, str]:
        return self._parse_name_registry(self.GREENHOUSE_COMPANY_NAMES)

    @property
    def lever_company_name_map(self) -> dict[str, str]:
        return self._parse_name_registry(self.LEVER_COMPANY_NAMES)

    def ensure_storage_directory(self) -> Path:
        """Create the local storage directory if it does not yet exist."""
        resolved = self.STORAGE_PATH.resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        return resolved


def validate_settings(settings_cls: type[Settings] = Settings) -> Settings:
    """Instantiate Settings and raise a clear ConfigurationError on failure."""
    try:
        instance = settings_cls()
        if instance.APP_ENV in ("staging", "production") and (
            instance.APP_SECRET_KEY == "change-me-to-a-secure-random-string-in-production"
            or len(instance.APP_SECRET_KEY) < 32
        ):
            raise ConfigurationError(
                "Invalid configuration: APP_SECRET_KEY must be at least 32 characters "
                "and must not use the example placeholder in staging/production."
            )
        return instance
    except ValidationError as exc:
        problems: list[str] = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            msg = err["msg"]
            problems.append(f"  - {loc}: {msg}")
        formatted = "\n".join(problems)
        raise ConfigurationError(
            "Startup configuration validation failed. "
            "Check your environment variables or .env file:\n"
            f"{formatted}"
        ) from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return validate_settings()
