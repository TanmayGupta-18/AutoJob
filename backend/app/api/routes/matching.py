"""AI job matching and recommendation APIs."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import AIToolkitDep, AppSettings, DBSession
from app.core.exceptions import NotFoundError
from app.models import JobMatch
from app.modules.job_matching import service
from app.modules.profile import service as profile_service
from app.schemas.matching import (
    BatchEvaluateRequest,
    BatchEvaluateResponse,
    EvaluateJobRequest,
    MatchDetail,
    MatchingStatusResponse,
    MatchSummary,
    ProfileReadiness,
    RecommendationsResponse,
)

router = APIRouter(prefix="/matching", tags=["Job Matching"])


def _readiness(db) -> ProfileReadiness:
    profile = profile_service.get_profile(db)
    if profile is None:
        return ProfileReadiness(exists=False)
    return ProfileReadiness(
        exists=True, skills_count=len(profile.user_skills), evidence_items=len(profile.professional_items)
    )


@router.get("/status", response_model=MatchingStatusResponse)
def matching_status(db: DBSession, toolkit: AIToolkitDep) -> MatchingStatusResponse:
    """Which AI providers are configured (booleans only; never credentials)."""
    return MatchingStatusResponse(ai=toolkit.status(), profile=_readiness(db))


@router.get("/recommendations", response_model=RecommendationsResponse)
def recommendations(
    db: DBSession,
    min_score: float = Query(default=0, ge=0, le=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    include_inactive: bool = Query(default=False),
) -> RecommendationsResponse:
    rows, total, candidate, _profile = service.list_recommendations(
        db, min_score=min_score, limit=limit, offset=offset, include_inactive=include_inactive
    )
    pfp = service.candidate_fingerprint(candidate) if candidate else None
    return RecommendationsResponse(
        items=[service.match_summary(m, j, pfp) for m, j in rows],
        total=total, limit=limit, offset=offset, profile=_readiness(db),
    )


@router.get("/jobs/{job_id}", response_model=MatchDetail)
def get_match(job_id: UUID, db: DBSession) -> MatchDetail:
    profile, candidate = service.load_profile_and_candidate(db)
    job = service.get_job_or_404(db, job_id)
    match = db.scalar(select(JobMatch).where(JobMatch.user_profile_id == profile.id, JobMatch.job_id == job_id))
    if match is None:
        raise NotFoundError("This job has not been evaluated yet.")
    return MatchDetail.model_validate(service.match_detail(match, job, service.candidate_fingerprint(candidate)))


@router.post("/jobs/{job_id}/evaluate", response_model=MatchDetail)
def evaluate_one(
    job_id: UUID, body: EvaluateJobRequest, db: DBSession, settings: AppSettings, toolkit: AIToolkitDep
) -> MatchDetail:
    profile, candidate = service.load_profile_and_candidate(db)
    job = service.get_job_or_404(db, job_id)
    match, _ = service.evaluate_job(
        db,
        settings,
        toolkit,
        job,
        profile,
        candidate,
        force=body.force,
        force_extraction=body.force_extraction,
    )
    db.commit()
    return MatchDetail.model_validate(service.match_detail(match, job, service.candidate_fingerprint(candidate)))


@router.post("/evaluate", response_model=BatchEvaluateResponse)
def evaluate_batch(
    body: BatchEvaluateRequest, db: DBSession, settings: AppSettings, toolkit: AIToolkitDep
) -> BatchEvaluateResponse:
    """Evaluate up to ``limit`` not-yet-evaluated active jobs (or the given job_ids)."""
    result = service.evaluate_many(
        db, settings, toolkit, job_ids=body.job_ids, limit=body.limit, force=body.force
    )
    pfp = service.candidate_fingerprint(result["candidate"])
    return BatchEvaluateResponse(
        evaluated=len(result["evaluated"]),
        failed=result["failed"],
        remaining=result["remaining"],
        results=[service.match_summary(m, j, pfp) for m, j in result["evaluated"]],
    )
