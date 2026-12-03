"""Tests for configuration validation and FastAPI startup behavior."""

from __future__ import annotations

import pytest

from app.core.config import ConfigurationError, Settings, validate_settings
from app.main import create_app


def test_validate_settings_rejects_empty_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", "   ")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/job_assistant"
    )
    with pytest.raises(ConfigurationError, match="APP_SECRET_KEY"):
        validate_settings(Settings)


def test_validate_settings_rejects_non_postgres_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", "valid-test-secret-key")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./test.db")
    with pytest.raises(ConfigurationError, match="DATABASE_URL"):
        validate_settings(Settings)


def test_validate_settings_rejects_non_positive_embedding_dimension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", "valid-test-secret-key")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/job_assistant"
    )
    monkeypatch.setenv("EMBEDDING_DIMENSION", "0")
    with pytest.raises(ConfigurationError, match="EMBEDDING_DIMENSION"):
        validate_settings(Settings)


def test_fastapi_app_starts_and_exposes_v1_routes(test_settings: Settings) -> None:
    app = create_app(settings_override=test_settings)
    route_paths = {route.path for route in app.routes}
    assert "/api/v1/health" in route_paths
    assert "/api/v1/health/database" in route_paths
    assert "/api/v1/health/vector" in route_paths
