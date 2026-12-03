"""Tests for centralized FastAPI exception handling and structured error envelopes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.main import create_app


def test_centralized_exception_handlers_return_structured_envelope(
    test_settings: Settings,
) -> None:
    app = create_app(settings_override=test_settings)
    test_router = APIRouter(prefix="/api/v1/_test")

    @test_router.get("/not-found")
    def raise_not_found() -> None:
        raise NotFoundError("Item was not found.", details={"item_id": "123"})

    @test_router.get("/conflict")
    def raise_conflict() -> None:
        raise ConflictError("Duplicate record.")

    @test_router.get("/validate/{item_id}")
    def validate_param(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @test_router.get("/boom")
    def raise_unhandled() -> None:
        raise RuntimeError("sensitive internal detail")

    app.include_router(test_router)

    with TestClient(app, raise_server_exceptions=False) as client:
        r404 = client.get("/api/v1/_test/not-found")
        assert r404.status_code == 404
        assert r404.json() == {
            "error": {
                "code": "not_found",
                "message": "Item was not found.",
                "details": {"item_id": "123"},
            }
        }

        r409 = client.get("/api/v1/_test/conflict")
        assert r409.status_code == 409
        assert r409.json()["error"]["code"] == "conflict"

        r422 = client.get("/api/v1/_test/validate/not-an-int")
        assert r422.status_code == 422
        assert r422.json()["error"]["code"] == "validation_error"

        r500 = client.get("/api/v1/_test/boom")
        assert r500.status_code == 500
        body500 = r500.json()
        assert body500["error"]["code"] == "internal_server_error"
        assert "sensitive internal detail" not in body500["error"]["message"]
