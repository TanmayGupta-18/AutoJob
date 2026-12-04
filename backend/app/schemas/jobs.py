"""Pydantic schemas for job discovery, marketplace listing, and JD reader."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class JobListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source: str
    external_job_id: str
    title: str
    company_name: str
    location_city: str | None = None
    location_state: str | None = None
    country: str = "India"
    work_mode: str | None = None
    employment_type: str | None = None
    experience_min_years: Decimal | None = None
    experience_max_years: Decimal | None = None
    salary_min_inr: int | None = None
    salary_max_inr: int | None = None
    salary_currency: str = "INR"
    salary_raw: str | None = None
    apply_url: str | None = None
    status: str = "active"
    is_active: bool = True
    posted_at: datetime | None = None
    last_seen_at: datetime | None = None
    created_at: datetime | None = None
    also_seen_sources: list[Any] = Field(default_factory=list)
    company_name_is_heuristic: bool = False
    title_is_heuristic: bool = False


class JobDetail(JobListItem):
    description_text: str
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    company_name_is_heuristic: bool = False
    title_is_heuristic: bool = False
    content_fingerprint: str | None = None
    expires_at: datetime | None = None
    expired_at: datetime | None = None


class JobListResponse(BaseModel):
    items: list[JobListItem]
    total: int
    page: int
    page_size: int


class JobSearchRequest(BaseModel):
    query: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=200)
    sources: list[str] | None = None
    page: int = Field(default=1, ge=1)
    results_per_page: int = Field(default=20, ge=1, le=50)
    persist: bool = True


class JobSearchResponse(BaseModel):
    items: list[JobDetail]
    sources_queried: list[str]
    sources_skipped: list[str]
    errors: list[dict[str, str]] = Field(default_factory=list)
    persisted: int = 0


class JobRefreshRequest(BaseModel):
    query: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=200)
    sources: list[str] | None = None
    results_per_page: int = Field(default=20, ge=1, le=50)
    # Only expire when True AND providers report a complete unfiltered board dump.
    complete_refresh: bool = False


class JobRefreshResponse(BaseModel):
    upserted: int
    expired: int
    sources_queried: list[str]
    sources_skipped: list[str]
    errors: list[dict[str, str]] = Field(default_factory=list)


class JDImportUrlRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


class JDImportTextRequest(BaseModel):
    text: str = Field(..., min_length=20, max_length=200_000)
    source_label: str | None = Field(default="pasted_text", max_length=100)


class JDImportResult(BaseModel):
    company_name: str | None = None
    role_title: str | None = None
    description_text: str
    source_url: str | None = None
    apply_url: str | None = None
    extraction_notes: list[str] = Field(default_factory=list)
    job: JobDetail | None = None


class NormalizedJobDraft(BaseModel):
    """Internal normalized representation used by providers and the store."""

    source: str
    external_job_id: str
    title: str
    company_name: str
    location_city: str | None = None
    location_state: str | None = None
    country: str = "India"
    work_mode: str | None = None
    employment_type: str | None = None
    experience_min_years: Decimal | None = None
    experience_max_years: Decimal | None = None
    salary_min_inr: int | None = None
    salary_max_inr: int | None = None
    salary_currency: str = "INR"
    salary_raw: str | None = None
    description_text: str
    apply_url: str | None = None
    posted_at: datetime | None = None
    expires_at: datetime | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    company_name_is_heuristic: bool = False
    title_is_heuristic: bool = False
