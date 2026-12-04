"""Embedding dimension resolution helper.

Phase 1 intentionally avoids hardcoding an arbitrary vector dimension before an
embedding model is selected. When EMBEDDING_DIMENSION is unset, pgvector
columns use an unconstrained `vector` type and rows store `embedding_model` and
`embedding_dimension` metadata alongside each vector. Once a model is chosen in
Phase 2, setting EMBEDDING_DIMENSION and adding a targeted HNSW/IVFFlat index
migration locks in fixed-dimension indexing without schema rework.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from pgvector.sqlalchemy import Vector


def resolve_embedding_dimension() -> int | None:
    """Resolve optional EMBEDDING_DIMENSION from environment without requiring full settings."""
    load_dotenv(override=False)
    raw = os.getenv("EMBEDDING_DIMENSION", "").strip()
    if not raw:
        return None
    dim = int(raw)
    if dim <= 0:
        raise ValueError("EMBEDDING_DIMENSION must be a positive integer.")
    return dim


def configured_vector_type() -> Vector:
    """Return a pgvector SQLAlchemy column type using the configured dimension if set."""
    dim = resolve_embedding_dimension()
    return Vector(dim) if dim is not None else Vector()
