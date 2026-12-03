"""Shared Pydantic schema base classes and error envelope models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """Base schema enforcing consistent Pydantic v2 ORM and field conventions."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class ErrorDetail(BaseSchema):
    """Structured error payload returned by exception handlers."""

    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseSchema):
    """Top-level error response envelope."""

    error: ErrorDetail
