"""Health check response schemas."""

from __future__ import annotations

from typing import Literal

from app.schemas.common import BaseSchema


class HealthResponse(BaseSchema):
    """Application liveness response."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str


class DatabaseHealthResponse(BaseSchema):
    """PostgreSQL connectivity check response."""

    status: Literal["ok", "error"]
    database: str
    latency_ms: float | None = None
    server_version: str | None = None
    detail: str


class VectorHealthResponse(BaseSchema):
    """pgvector extension check response."""

    status: Literal["ok", "error"]
    extension: str
    extension_version: str | None = None
    detail: str
