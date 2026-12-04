"""Database and pgvector health check services."""

from __future__ import annotations

import time
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DatabaseHealthStatus:
    """Result of checking PostgreSQL connectivity."""

    healthy: bool
    database: str
    latency_ms: float | None
    server_version: str | None
    detail: str


@dataclass(frozen=True, slots=True)
class VectorHealthStatus:
    """Result of checking pgvector extension installation and usability."""

    healthy: bool
    extension: str
    extension_version: str | None
    detail: str


def check_database_health(db: Session) -> DatabaseHealthStatus:
    """Verify PostgreSQL is reachable and responsive."""
    start = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        version_row = db.execute(text("SHOW server_version")).scalar_one_or_none()
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return DatabaseHealthStatus(
            healthy=True,
            database="postgresql",
            latency_ms=latency_ms,
            server_version=str(version_row) if version_row is not None else None,
            detail="PostgreSQL connection is healthy.",
        )
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed", extra={"error": str(exc)})
        return DatabaseHealthStatus(
            healthy=False,
            database="postgresql",
            latency_ms=None,
            server_version=None,
            detail="PostgreSQL is unreachable.",
        )


def check_vector_health(db: Session) -> VectorHealthStatus:
    """Verify the pgvector extension is installed and vector operations succeed."""
    try:
        ext_version = db.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()

        if ext_version is None:
            return VectorHealthStatus(
                healthy=False,
                extension="vector",
                extension_version=None,
                detail="The pgvector extension is not installed in this database.",
            )

        db.execute(text("SELECT '[1, 2, 3]'::vector"))
        return VectorHealthStatus(
            healthy=True,
            extension="vector",
            extension_version=str(ext_version),
            detail="pgvector extension is installed and accessible.",
        )
    except SQLAlchemyError as exc:
        logger.warning("pgvector health check failed", extra={"error": str(exc)})
        return VectorHealthStatus(
            healthy=False,
            extension="vector",
            extension_version=None,
            detail="pgvector extension check failed.",
        )
