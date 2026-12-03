"""Tests for health check endpoints and error handling."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.session import get_db
from app.main import create_app


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "AI Job Assistant"
    assert "version" in body
    assert "environment" in body


def test_database_health_endpoint_succeeds(client: TestClient) -> None:
    response = client.get("/api/v1/health/database")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "postgresql"
    assert body["server_version"] is not None
    assert isinstance(body["latency_ms"], float)


def test_vector_health_endpoint_succeeds(client: TestClient) -> None:
    response = client.get("/api/v1/health/vector")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["extension"] == "vector"
    assert body["extension_version"] is not None


def test_database_health_returns_503_when_unreachable(test_settings: Settings) -> None:
    class BrokenSession:
        def execute(self, *_args: object, **_kwargs: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app = create_app(settings_override=test_settings)

    def override_broken_db() -> Session:
        return BrokenSession()  # type: ignore[return-value]

    app.dependency_overrides[get_db] = override_broken_db

    with TestClient(app) as broken_client:
        response = broken_client.get("/api/v1/health/database")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "error"
        assert body["detail"] == "PostgreSQL is unreachable."
