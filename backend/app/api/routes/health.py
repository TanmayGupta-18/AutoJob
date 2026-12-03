"""Health check API routes (thin HTTP layer delegating checks to database services)."""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.api.deps import AppSettings, DBSession
from app.database.health import check_database_health, check_vector_health
from app.schemas.health import (
    DatabaseHealthResponse,
    HealthResponse,
    VectorHealthResponse,
)

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Application health check",
)
def get_application_health(settings: AppSettings) -> HealthResponse:
    """Return whether the FastAPI application is running."""
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
    )


@router.get(
    "/database",
    response_model=DatabaseHealthResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": DatabaseHealthResponse}},
    summary="PostgreSQL connectivity check",
)
def get_database_health(db: DBSession) -> DatabaseHealthResponse | JSONResponse:
    """Check whether PostgreSQL is reachable."""
    result = check_database_health(db)
    payload = DatabaseHealthResponse(
        status="ok" if result.healthy else "error",
        database=result.database,
        latency_ms=result.latency_ms,
        server_version=result.server_version,
        detail=result.detail,
    )
    if not result.healthy:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
    return payload


@router.get(
    "/vector",
    response_model=VectorHealthResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": VectorHealthResponse}},
    summary="pgvector availability check",
)
def get_vector_health(db: DBSession) -> VectorHealthResponse | JSONResponse:
    """Check whether the pgvector extension is installed and accessible."""
    result = check_vector_health(db)
    payload = VectorHealthResponse(
        status="ok" if result.healthy else "error",
        extension=result.extension,
        extension_version=result.extension_version,
        detail=result.detail,
    )
    if not result.healthy:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
    return payload
