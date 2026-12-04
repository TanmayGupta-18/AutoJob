"""Job normalization, persistence, search, and refresh orchestration."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Sequence

import httpx
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.job import Job
from app.modules.job_discovery.jd_reader import (
    extract_from_pasted_text,
    extract_from_pdf,
    extract_from_url,
)
from app.modules.job_discovery.providers import JobProvider, build_providers
from app.schemas.jobs import NormalizedJobDraft

logger = logging.getLogger(__name__)


def content_fingerprint_for(title: str, company: str, description: str) -> str:
    blob = f"{title.strip().lower()}|{company.strip().lower()}|{description.strip().lower()}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def draft_to_fingerprint(draft: NormalizedJobDraft) -> str:
    return content_fingerprint_for(draft.title, draft.company_name, draft.description_text)


def upsert_job(db: Session, draft: NormalizedJobDraft) -> tuple[Job, bool]:
    """Insert or update a job by (source, external_job_id). Returns (job, created)."""
    fingerprint = draft_to_fingerprint(draft)
    existing = db.scalar(
        select(Job).where(
            Job.source == draft.source,
            Job.external_job_id == draft.external_job_id,
        )
    )
    now = datetime.now(timezone.utc)
    if existing is None:
        # Cross-source tracking: keep separate rows (preserve source-specific apply URLs)
        # but record fingerprint peers in also_seen_sources without merging records.
        twins = list(
            db.scalars(
                select(Job).where(
                    Job.content_fingerprint == fingerprint,
                    Job.source != draft.source,
                )
            ).all()
        )
        seen = sorted({t.source for t in twins})
        job = Job(
            source=draft.source,
            external_job_id=draft.external_job_id,
            title=draft.title,
            company_name=draft.company_name,
            location_city=draft.location_city,
            location_state=draft.location_state,
            country=draft.country or "India",
            work_mode=draft.work_mode,
            employment_type=draft.employment_type,
            experience_min_years=draft.experience_min_years,
            experience_max_years=draft.experience_max_years,
            salary_min_inr=draft.salary_min_inr,
            salary_max_inr=draft.salary_max_inr,
            salary_currency=draft.salary_currency or "INR",
            salary_raw=draft.salary_raw,
            description_text=draft.description_text,
            apply_url=draft.apply_url,
            status="active",
            is_active=True,
            posted_at=draft.posted_at,
            expires_at=draft.expires_at,
            last_seen_at=now,
            raw_payload={
                **(draft.raw_payload or {}),
                "_company_name_is_heuristic": bool(
                    getattr(draft, "company_name_is_heuristic", False)
                ),
                "_title_is_heuristic": bool(getattr(draft, "title_is_heuristic", False)),
            },
            content_fingerprint=fingerprint,
            also_seen_sources=seen,
        )
        db.add(job)
        db.flush()
        # Bidirectional note on existing twins (do not merge rows or overwrite their apply_url)
        for twin in twins:
            sources = list(twin.also_seen_sources or [])
            if draft.source not in sources:
                sources.append(draft.source)
                twin.also_seen_sources = sources
        db.flush()
        return job, True

    existing.title = draft.title
    existing.company_name = draft.company_name
    existing.location_city = draft.location_city
    existing.location_state = draft.location_state
    existing.country = draft.country or existing.country or "India"
    existing.work_mode = draft.work_mode or existing.work_mode
    existing.employment_type = draft.employment_type or existing.employment_type
    existing.experience_min_years = draft.experience_min_years
    existing.experience_max_years = draft.experience_max_years
    existing.salary_min_inr = draft.salary_min_inr
    existing.salary_max_inr = draft.salary_max_inr
    existing.salary_currency = draft.salary_currency or existing.salary_currency
    existing.salary_raw = draft.salary_raw or existing.salary_raw
    # Prefer longer description if new one is only a snippet
    if draft.description_text and (
        not existing.description_text
        or len(draft.description_text) >= len(existing.description_text)
    ):
        existing.description_text = draft.description_text
    existing.apply_url = draft.apply_url or existing.apply_url
    existing.posted_at = draft.posted_at or existing.posted_at
    existing.expires_at = draft.expires_at or existing.expires_at
    existing.raw_payload = draft.raw_payload or existing.raw_payload
    existing.content_fingerprint = fingerprint
    existing.status = "active"
    existing.is_active = True
    existing.expired_at = None
    existing.last_seen_at = now
    db.flush()
    return existing, False


def expire_missing(
    db: Session,
    *,
    source: str,
    seen_external_ids: set[str],
    board_key: str | None = None,
) -> int:
    """Mark active jobs from *source* as expired when not present in this refresh set.

    When ``board_key`` is set (Greenhouse token / Lever site), only jobs whose
    ``external_job_id`` is prefixed with ``{board_key}:`` are considered. This
    prevents a successful board from expiring jobs that belong to a different
    board that 404'd or failed.
    """
    if not seen_external_ids:
        return 0
    now = datetime.now(timezone.utc)
    stmt = select(Job).where(
        Job.source == source,
        Job.is_active.is_(True),
        Job.external_job_id.not_in(seen_external_ids),
    )
    if board_key:
        prefix = f"{board_key}:"
        stmt = stmt.where(Job.external_job_id.startswith(prefix))
    rows = db.scalars(stmt).all()
    count = 0
    for job in rows:
        job.is_active = False
        job.status = "expired"
        job.expired_at = now
        count += 1
    if count:
        db.flush()
    return count


def list_jobs(
    db: Session,
    *,
    query: str | None = None,
    location: str | None = None,
    source: str | None = None,
    active_only: bool = True,
    page: int = 1,
    page_size: int = 20,
    sort: str = "newest",
) -> tuple[list[Job], int]:
    stmt: Select[Any] = select(Job)
    count_stmt: Select[Any] = select(func.count()).select_from(Job)
    filters = []
    if active_only:
        filters.append(Job.is_active.is_(True))
    if source:
        filters.append(Job.source == source)
    if query:
        pattern = f"%{query.strip()}%"
        filters.append(
            or_(
                Job.title.ilike(pattern),
                Job.company_name.ilike(pattern),
                Job.description_text.ilike(pattern),
            )
        )
    if location:
        pattern = f"%{location.strip()}%"
        filters.append(
            or_(
                Job.location_city.ilike(pattern),
                Job.location_state.ilike(pattern),
                Job.country.ilike(pattern),
            )
        )
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)
    total = int(db.scalar(count_stmt) or 0)
    sort_key = (sort or "newest").strip().lower()
    if sort_key == "oldest":
        stmt = stmt.order_by(Job.posted_at.asc().nullslast(), Job.created_at.asc())
    elif sort_key == "company":
        stmt = stmt.order_by(Job.company_name.asc(), Job.title.asc())
    elif sort_key == "title":
        stmt = stmt.order_by(Job.title.asc(), Job.company_name.asc())
    else:
        stmt = stmt.order_by(Job.posted_at.desc().nullslast(), Job.created_at.desc())
    stmt = stmt.offset(max(0, (page - 1) * page_size)).limit(page_size)
    items = list(db.scalars(stmt).all())
    return items, total


def get_job(db: Session, job_id) -> Job | None:
    return db.get(Job, job_id)


def search_providers(
    settings: Settings,
    *,
    query: str | None,
    location: str | None,
    sources: Sequence[str] | None,
    page: int,
    results_per_page: int,
    client: httpx.Client | None = None,
    require_complete: bool = False,
) -> tuple[
    list[NormalizedJobDraft],
    list[str],
    list[str],
    list[dict[str, str]],
    list,  # list[BoardFetchResult] for complete board fetches
]:
    """Query providers.

    When ``require_complete`` is True, Greenhouse/Lever use per-board
    ``fetch_complete_boards()``. Completeness is tracked **per board/site**,
    never as a provider-wide flag. Adzuna is never complete.
    """
    from app.modules.job_discovery.providers import BoardFetchResult, build_providers

    providers = build_providers(settings, client=client)
    wanted = {s.lower() for s in sources} if sources else None
    drafts: list[NormalizedJobDraft] = []
    queried: list[str] = []
    skipped: list[str] = []
    errors: list[dict[str, str]] = []
    board_results: list[BoardFetchResult] = []
    unfiltered = not (query and str(query).strip()) and not (location and str(location).strip())
    try:
        for provider in providers:
            if wanted is not None and provider.name not in wanted:
                skipped.append(provider.name)
                continue
            if not provider.is_configured():
                skipped.append(provider.name)
                continue
            queried.append(provider.name)
            try:
                if (
                    require_complete
                    and unfiltered
                    and hasattr(provider, "fetch_complete_boards")
                ):
                    results = provider.fetch_complete_boards()  # type: ignore[attr-defined]
                    board_results.extend(results)
                    for br in results:
                        drafts.extend(br.drafts)
                        if not br.success and br.error:
                            errors.append(
                                {
                                    "source": provider.name,
                                    "board": br.board_key,
                                    "error": br.error,
                                }
                            )
                else:
                    found = provider.search(
                        query=query,
                        location=location,
                        page=page,
                        results_per_page=results_per_page,
                    )
                    drafts.extend(found)
                    # Keyword/paginated/Adzuna paths never produce board_results
            except Exception as exc:  # noqa: BLE001
                logger.exception("Provider %s failed", provider.name)
                errors.append({"source": provider.name, "error": str(exc)})
    finally:
        if client is None:
            for provider in providers:
                provider.close()
    return drafts, queried, skipped, errors, board_results



def persist_drafts(db: Session, drafts: Sequence[NormalizedJobDraft]) -> int:
    count = 0
    for draft in drafts:
        _, created = upsert_job(db, draft)
        if created:
            count += 1
    return count


def refresh_from_providers(
    db: Session,
    settings: Settings,
    *,
    query: str | None,
    location: str | None,
    sources: Sequence[str] | None,
    results_per_page: int,
    client: httpx.Client | None = None,
    complete_refresh: bool = False,
) -> tuple[int, int, list[str], list[str], list[dict[str, str]]]:
    """Search providers and upsert results.

    Expiration is **disabled by default**. It only runs when
    ``complete_refresh=True`` and only for individual Greenhouse boards /
    Lever sites that returned a successful, non-empty complete dump.
    A 404, 5xx, network error, or empty list on one board never expires
    that board's jobs—even if sibling boards succeeded. Adzuna never expires.
    """
    drafts, queried, skipped, errors, board_results = search_providers(
        settings,
        query=query,
        location=location,
        sources=sources,
        page=1,
        results_per_page=results_per_page,
        client=client,
        require_complete=complete_refresh,
    )
    upserted = 0
    for draft in drafts:
        upsert_job(db, draft)
        upserted += 1

    expired = 0
    if complete_refresh and board_results:
        for br in board_results:
            # Strict gates: success, non-empty, and only that board's ID space
            if not br.success or br.empty:
                continue
            if br.provider == "adzuna":
                continue
            expired += expire_missing(
                db,
                source=br.provider,
                seen_external_ids=br.seen_external_ids,
                board_key=br.board_key,
            )
    return upserted, expired, queried, skipped, errors



def import_jd_text(
    db: Session,
    *,
    text: str,
    source_label: str = "pasted_text",
) -> tuple[dict[str, Any], Job]:
    extracted = extract_from_pasted_text(text, source_label=source_label)
    draft = _extracted_to_draft(extracted)
    job, _ = upsert_job(db, draft)
    return extracted, job


def import_jd_pdf(db: Session, content: bytes) -> tuple[dict[str, Any], Job]:
    extracted = extract_from_pdf(content)
    draft = _extracted_to_draft(extracted)
    job, _ = upsert_job(db, draft)
    return extracted, job


def import_jd_url(
    db: Session,
    settings: Settings,
    url: str,
    client: httpx.Client | None = None,
) -> tuple[dict[str, Any], Job]:
    extracted = extract_from_url(url, settings, client=client)
    draft = _extracted_to_draft(extracted)
    job, _ = upsert_job(db, draft)
    return extracted, job


def _extracted_to_draft(extracted: dict[str, Any]) -> NormalizedJobDraft:
    source_label = extracted.get("source_label") or "manual"
    source_url = extracted.get("source_url") or extracted.get("apply_url") or "manual"
    external_id = hashlib.sha256(
        f"{source_label}|{source_url}|{extracted.get('role_title')}|{extracted.get('description_text', '')[:500]}".encode()
    ).hexdigest()[:32]
    title = extracted.get("role_title")
    company = extracted.get("company_name")
    title_is_heuristic = bool(extracted.get("title_is_heuristic")) or not title
    company_is_heuristic = bool(extracted.get("company_name_is_heuristic")) or not company
    return NormalizedJobDraft(
        source="jd_reader",
        external_job_id=external_id,
        title=(title or "Untitled role")[:300],
        company_name=(company or "Unknown company")[:255],
        country="India",
        description_text=extracted.get("description_text") or "",
        apply_url=extracted.get("apply_url"),
        raw_payload={
            "source_label": source_label,
            "source_url": extracted.get("source_url"),
            "extraction_notes": extracted.get("extraction_notes") or [],
            "_company_name_is_heuristic": company_is_heuristic,
            "_title_is_heuristic": title_is_heuristic,
        },
        company_name_is_heuristic=company_is_heuristic,
        title_is_heuristic=title_is_heuristic,
    )
