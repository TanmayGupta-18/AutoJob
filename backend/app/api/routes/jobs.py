"""Job marketplace and JD Reader API routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.config import Settings
from app.core.exceptions import AppError
from app.modules.job_discovery import service as job_service
from app.schemas.jobs import (
    JDImportResult,
    JDImportTextRequest,
    JDImportUrlRequest,
    JobDetail,
    JobListItem,
    JobListResponse,
    JobRefreshRequest,
    JobRefreshResponse,
    JobSearchRequest,
    JobSearchResponse,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _heuristic_flags(job) -> dict:
    payload = job.raw_payload or {}
    return {
        "company_name_is_heuristic": bool(payload.get("_company_name_is_heuristic")),
        "title_is_heuristic": bool(payload.get("_title_is_heuristic")),
    }


def _to_list_item(job) -> JobListItem:
    data = JobListItem.model_validate(job).model_dump()
    data.update(_heuristic_flags(job))
    return JobListItem.model_validate(data)


def _to_detail(job) -> JobDetail:
    data = JobDetail.model_validate(job).model_dump()
    data.update(_heuristic_flags(job))
    return JobDetail.model_validate(data)


@router.get("", response_model=JobListResponse)
def list_stored_jobs(
    db: Annotated[Session, Depends(get_db)],
    q: str | None = Query(default=None, max_length=300),
    location: str | None = Query(default=None, max_length=200),
    source: str | None = Query(default=None, max_length=100),
    active_only: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    sort: str = Query(default="newest", pattern="^(newest|oldest|company|title)$"),
) -> JobListResponse:
    items, total = job_service.list_jobs(
        db,
        query=q,
        location=location,
        source=source,
        active_only=active_only,
        page=page,
        page_size=page_size,
        sort=sort,
    )
    return JobListResponse(
        items=[_to_list_item(j) for j in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{job_id}", response_model=JobDetail)
def get_job_detail(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> JobDetail:
    job = job_service.get_job(db, job_id)
    if job is None:
        raise AppError("Job not found.", status_code=404, code="job_not_found")
    return _to_detail(job)


@router.post("/search", response_model=JobSearchResponse)
def search_jobs(
    body: JobSearchRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JobSearchResponse:
    drafts, queried, skipped, errors, _board_results = job_service.search_providers(
        settings,
        query=body.query,
        location=body.location,
        sources=body.sources,
        page=body.page,
        results_per_page=body.results_per_page,
    )
    persisted = 0
    details: list[JobDetail] = []
    if body.persist:
        for draft in drafts:
            job, created = job_service.upsert_job(db, draft)
            if created:
                persisted += 1
            details.append(_to_detail(job))
        db.commit()
    else:
        # Return normalized drafts without DB ids
        for draft in drafts:
            details.append(
                JobDetail(
                    id=UUID(int=0),
                    source=draft.source,
                    external_job_id=draft.external_job_id,
                    title=draft.title,
                    company_name=draft.company_name,
                    location_city=draft.location_city,
                    location_state=draft.location_state,
                    country=draft.country,
                    work_mode=draft.work_mode,
                    employment_type=draft.employment_type,
                    experience_min_years=draft.experience_min_years,
                    experience_max_years=draft.experience_max_years,
                    salary_min_inr=draft.salary_min_inr,
                    salary_max_inr=draft.salary_max_inr,
                    salary_currency=draft.salary_currency,
                    salary_raw=draft.salary_raw,
                    apply_url=draft.apply_url,
                    description_text=draft.description_text,
                    raw_payload=draft.raw_payload,
                    posted_at=draft.posted_at,
                )
            )
    return JobSearchResponse(
        items=details,
        sources_queried=queried,
        sources_skipped=skipped,
        errors=errors,
        persisted=persisted,
    )


@router.post("/refresh", response_model=JobRefreshResponse)
def refresh_jobs(
    body: JobRefreshRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JobRefreshResponse:
    upserted, expired, queried, skipped, errors = job_service.refresh_from_providers(
        db,
        settings,
        query=body.query,
        location=body.location,
        sources=body.sources,
        results_per_page=body.results_per_page,
        complete_refresh=bool(getattr(body, "complete_refresh", False)),
    )
    db.commit()
    return JobRefreshResponse(
        upserted=upserted,
        expired=expired,
        sources_queried=queried,
        sources_skipped=skipped,
        errors=errors,
    )


@router.post("/import/text", response_model=JDImportResult)
def import_jd_text(
    body: JDImportTextRequest,
    db: Annotated[Session, Depends(get_db)],
) -> JDImportResult:
    extracted, job = job_service.import_jd_text(
        db, text=body.text, source_label=body.source_label or "pasted_text"
    )
    db.commit()
    return JDImportResult(
        company_name=extracted.get("company_name"),
        role_title=extracted.get("role_title"),
        description_text=extracted["description_text"],
        source_url=extracted.get("source_url"),
        apply_url=extracted.get("apply_url"),
        extraction_notes=extracted.get("extraction_notes") or [],
        job=_to_detail(job),
    )


@router.post("/import/url", response_model=JDImportResult)
def import_jd_url(
    body: JDImportUrlRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JDImportResult:
    extracted, job = job_service.import_jd_url(db, settings, body.url)
    db.commit()
    return JDImportResult(
        company_name=extracted.get("company_name"),
        role_title=extracted.get("role_title"),
        description_text=extracted["description_text"],
        source_url=extracted.get("source_url"),
        apply_url=extracted.get("apply_url"),
        extraction_notes=extracted.get("extraction_notes") or [],
        job=_to_detail(job),
    )


@router.post("/import/pdf", response_model=JDImportResult)
async def import_jd_pdf(
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> JDImportResult:
    filename = (file.filename or "").lower()
    if not (filename.endswith(".pdf") or (file.content_type or "").endswith("pdf")):
        raise AppError(
            "Only PDF files are supported for JD import.",
            status_code=400,
            code="unsupported_file_type",
        )
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise AppError(
            "PDF exceeds the 10 MB limit.",
            status_code=400,
            code="file_too_large",
        )
    extracted, job = job_service.import_jd_pdf(db, content)
    db.commit()
    return JDImportResult(
        company_name=extracted.get("company_name"),
        role_title=extracted.get("role_title"),
        description_text=extracted["description_text"],
        source_url=extracted.get("source_url"),
        apply_url=extracted.get("apply_url"),
        extraction_notes=extracted.get("extraction_notes") or [],
        job=_to_detail(job),
    )
