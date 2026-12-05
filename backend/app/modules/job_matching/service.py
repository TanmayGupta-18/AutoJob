"""Persistence + orchestration for job matching, built on existing tables only.

* ``job_requirements``  – extracted skills/qualifications/responsibilities/experience per job
  (plus one ``extraction_meta`` row holding the description hash used for cache invalidation).
* ``job_matches``       – scores + full explainable breakdown in ``explanation`` (JSONB).
* ``skill_gap_analysis``– one row per (profile, job) with matched / missing skills and actions.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.exceptions import AppError, NotFoundError
from app.models import Job, JobMatch, JobRequirement, Skill, SkillGapAnalysis, UserProfile
from app.modules.job_matching.candidate import build_candidate
from app.modules.job_matching.engine import Thresholds, run_match
from app.modules.job_matching.extraction import extract_requirements
from app.modules.job_matching.models import (
    Candidate,
    ExtractedRequirements,
    MatchOutcome,
    QualificationRequirement,
    SkillRequirement,
)
from app.modules.profile import service as profile_service

logger = logging.getLogger(__name__)

EXTRACTOR_VERSION = "p4-v1"
SCHEMA_VERSION = 1
T_QUAL, T_RESP, T_EXP, T_SENIORITY, T_META = (
    "qualification", "responsibility", "experience", "seniority", "extraction_meta",
)
OWNED_TYPES = ("required", "preferred", T_QUAL, T_RESP, T_EXP, T_SENIORITY, T_META)


# ---- fingerprints -------------------------------------------------------------------------
def job_fingerprint(job: Job) -> str:
    blob = f"{EXTRACTOR_VERSION}|{job.title}|{job.description_text}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def candidate_fingerprint(candidate: Candidate) -> str:
    data = candidate.model_dump(mode="json")
    # Relationship load order is not guaranteed; sort so the fingerprint is order-independent.
    data["rejected_skills"] = sorted(candidate.rejected_skills)
    data["skills"] = sorted(data["skills"], key=lambda s: s["canonical"])
    data["units"] = sorted(data["units"], key=lambda u: (u["kind"], u["label"], u["text"]))
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def _f(value: Any) -> float | None:
    return float(value) if value is not None else None


def job_context(job: Job) -> dict[str, Any]:
    return {
        "title": job.title,
        "location_city": job.location_city,
        "location_state": job.location_state,
        "work_mode": job.work_mode,
        "experience_min_years": _f(job.experience_min_years),
        "experience_max_years": _f(job.experience_max_years),
    }


# ---- candidate ---------------------------------------------------------------------------
def load_profile_and_candidate(db: Session) -> tuple[UserProfile, Candidate]:
    profile = profile_service.get_profile(db)
    if profile is None:
        raise AppError(
            "Create your profile (upload a resume or add skills) before generating recommendations.",
            status_code=409, code="profile_required",
        )
    return profile, build_candidate(profile_service.profile_payload(profile))


# ---- requirements persistence --------------------------------------------------------------
def _get_or_create_skill(db: Session, canonical: str, display: str) -> Skill:
    normalized = profile_service.normalize_skill(canonical)[:150]

    stmt = (
        pg_insert(Skill)
        .values(name=display[:150], normalized_name=normalized)
        .on_conflict_do_nothing(index_elements=[Skill.normalized_name])
        .returning(Skill.id)
    )

    skill_id = db.scalar(stmt)

    if skill_id is not None:
        skill = db.get(Skill, skill_id)
    else:
        skill = db.scalar(
            select(Skill).where(Skill.normalized_name == normalized)
        )

    if skill is None:
        raise RuntimeError(f"Could not retrieve skill: {normalized}")

    return skill

def _meta_text(job_hash: str, req: ExtractedRequirements) -> str:
    return f"sha256:{job_hash}|source={req.source}|provider={req.provider or ''}"


def load_cached_requirements(db: Session, job: Job) -> ExtractedRequirements | None:
    rows = list(db.scalars(select(JobRequirement).where(JobRequirement.job_id == job.id)))
    meta = next((r for r in rows if r.requirement_type == T_META), None)
    if meta is None or not meta.raw_requirement.startswith(f"sha256:{job_fingerprint(job)}"):
        return None
    info = dict(p.split("=", 1) for p in meta.raw_requirement.split("|")[1:] if "=" in p)
    out = ExtractedRequirements(source=info.get("source", "llm"), provider=info.get("provider") or None)  # type: ignore[arg-type]
    for r in rows:
        t = r.requirement_type
        if t in ("required", "preferred"):
            (out.required_skills if t == "required" else out.preferred_skills).append(
                SkillRequirement(name=r.raw_requirement, importance=t, min_years=_f(r.min_years))  # type: ignore[arg-type]
            )
        elif t == T_QUAL:
            out.qualifications.append(QualificationRequirement(text=r.raw_requirement, mandatory=r.is_mandatory))
        elif t == T_RESP:
            out.responsibilities.append(r.raw_requirement)
        elif t == T_EXP:
            out.min_experience_years = _f(r.min_years)
            m = re.search(r"max=([\d.]+)", r.raw_requirement)
            out.max_experience_years = float(m.group(1)) if m else None
        elif t == T_SENIORITY:
            out.seniority = r.raw_requirement
    return out


def persist_requirements(db: Session, job: Job, req: ExtractedRequirements) -> None:
    for row in db.scalars(
        select(JobRequirement).where(JobRequirement.job_id == job.id, JobRequirement.requirement_type.in_(OWNED_TYPES))
    ):
        db.delete(row)
    db.flush()
    seen_skills: set[tuple[str, str]] = set()

    for s in req.all_skills:
        normalized = profile_service.normalize_skill(s.canonical)
        key = (normalized, s.importance)

        if key in seen_skills:
            continue

        seen_skills.add(key)
        skill = _get_or_create_skill(db, s.canonical, s.name)
        db.add(JobRequirement(
            job_id=job.id, skill_id=skill.id, raw_requirement=s.name[:300], requirement_type=s.importance,
            min_years=Decimal(str(s.min_years)) if s.min_years is not None else None,
            is_mandatory=s.importance == "required",
        ))
    for q in req.qualifications:
        db.add(JobRequirement(job_id=job.id, raw_requirement=q.text[:300], requirement_type=T_QUAL, is_mandatory=q.mandatory))
    for text in req.responsibilities:
        db.add(JobRequirement(job_id=job.id, raw_requirement=text[:300], requirement_type=T_RESP, is_mandatory=False))
    if req.min_experience_years is not None:
        mx = f"|max={req.max_experience_years:g}" if req.max_experience_years is not None else ""
        db.add(JobRequirement(
            job_id=job.id, raw_requirement=f"experience{mx}", requirement_type=T_EXP,
            min_years=Decimal(str(req.min_experience_years)),
        ))
    if req.seniority:
        db.add(JobRequirement(job_id=job.id, raw_requirement=req.seniority[:300], requirement_type=T_SENIORITY, is_mandatory=False))
    db.add(JobRequirement(
        job_id=job.id, raw_requirement=_meta_text(job_fingerprint(job), req)[:300],
        requirement_type=T_META, is_mandatory=False,
    ))
    db.flush()


def ensure_requirements(
    db: Session, job: Job, toolkit, *, force_extraction: bool = False
) -> ExtractedRequirements:
    cached = load_cached_requirements(db, job)

    if force_extraction:
        req = extract_requirements(toolkit.llm, job.title, job.description_text)

        if cached is None or req.source != "heuristic":
            persist_requirements(db, job, req)
            return req

        # Preserve existing requirements if forced AI extraction fails.
        return cached

    if cached is None:
        req = extract_requirements(toolkit.llm, job.title, job.description_text)
        persist_requirements(db, job, req)
        return req

    if cached.source != "heuristic":
        return cached

    if not toolkit.llm.is_available:
        return cached

    req = extract_requirements(toolkit.llm, job.title, job.description_text)

    if req.source == "heuristic":
        return cached

    persist_requirements(db, job, req)
    return req


# ---- evaluation ------------------------------------------------------------------------------
def _thresholds(settings: Any) -> Thresholds:
    return Thresholds(
        match=settings.MATCH_SEMANTIC_MATCH_THRESHOLD,
        partial=settings.MATCH_SEMANTIC_PARTIAL_THRESHOLD,
        low=settings.MATCH_SEMANTIC_LOW_THRESHOLD,
        max_judge_items=settings.MATCH_MAX_LLM_JUDGE_ITEMS,
    )


def _dec(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(round(value, 2)))


def _explanation(outcome: MatchOutcome, pfp: str, jfp: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "profile_fingerprint": pfp,
        "job_fingerprint": jfp,
        "label": outcome.label,
        "confidence": outcome.confidence,
        "summary": outcome.summary,
        "components": [c.model_dump(mode="json") for c in outcome.components],
        "assessments": [a.model_dump(mode="json") for a in outcome.assessments],
        "actions": outcome.actions,
        "warnings": outcome.warnings,
        "meta": outcome.meta,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }


def _upsert_gap_analysis(db: Session, profile: UserProfile, job: Job, outcome: MatchOutcome) -> None:
    row = db.scalar(select(SkillGapAnalysis).where(
        SkillGapAnalysis.user_profile_id == profile.id,
        SkillGapAnalysis.target_job_id == job.id,
        SkillGapAnalysis.snapshot_id.is_(None),
    ))
    if row is None:
        row = SkillGapAnalysis(user_profile_id=profile.id, target_job_id=job.id, target_role=job.title[:200])
        db.add(row)
    skills_score = next((c.score for c in outcome.components if c.name == "skills"), None)
    row.target_role = job.title[:200]
    row.readiness_score = _dec(skills_score)
    # Only confirmed gaps; unverifiable requirements are surfaced as "add_evidence" actions instead.
    row.missing_skills = [
        {"name": a.requirement, "importance": a.importance, "reasoning": a.reasoning}
        for a in outcome.assessments if a.kind == "skill" and a.verdict == "MISSING"
    ]
    row.matched_skills = [
        {"name": a.requirement, "status": a.verdict, "method": a.method, "confidence": a.confidence}
        for a in outcome.assessments if a.kind == "skill" and a.verdict in ("MATCHED", "PARTIAL")
    ]
    row.recommendations = outcome.actions
    row.computed_at = datetime.now(timezone.utc)


def evaluate_job(
    db: Session,
    settings: Any,
    toolkit,
    job: Job,
    profile: UserProfile,
    candidate: Candidate,
    *,
    force: bool = False,
    force_extraction: bool = False,
) -> tuple[JobMatch, bool]:
    """Return (match, recomputed). Reuses the stored match when profile and job are unchanged."""
        # Serialize evaluations for the same job to prevent concurrent duplicate inserts.
    db.execute(
        select(Job.id)
        .where(Job.id == job.id)
        .with_for_update()
    )
    pfp, jfp = candidate_fingerprint(candidate), job_fingerprint(job)
    existing = db.scalar(select(JobMatch).where(JobMatch.user_profile_id == profile.id, JobMatch.job_id == job.id))
    if existing and not force:
        ex = existing.explanation or {}
        if ex.get("profile_fingerprint") == pfp and ex.get("job_fingerprint") == jfp:
            return existing, False

    requirements = ensure_requirements(
        db, job, toolkit, force_extraction=force_extraction
    )
    outcome = run_match(
        toolkit=toolkit, candidate=candidate, requirements=requirements,
        job=job_context(job), thresholds=_thresholds(settings),
    )
    comp = {c.name: c.score for c in outcome.components}
    values = dict(
        overall_score=_dec(outcome.overall_score), skill_score=_dec(comp.get("skills")),
        semantic_score=_dec(comp.get("semantic")), experience_score=_dec(comp.get("experience")),
        location_score=_dec(comp.get("location")), explanation=_explanation(outcome, pfp, jfp),
        computed_at=datetime.now(timezone.utc),
    )
    if existing is None:
        existing = JobMatch(user_profile_id=profile.id, job_id=job.id, match_status="suggested", **values)
        db.add(existing)
    else:  # keep user-driven status (saved/dismissed/applied…) untouched
        for k, v in values.items():
            setattr(existing, k, v)
    _upsert_gap_analysis(db, profile, job, outcome)
    db.flush()
    return existing, True


def get_job_or_404(db: Session, job_id: UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def evaluate_many(
    db: Session, settings: Any, toolkit, *, job_ids: list[UUID] | None, limit: int, force: bool
) -> dict[str, Any]:
    profile, candidate = load_profile_and_candidate(db)
    evaluated: list[tuple[JobMatch, Job]] = []
    failed: list[dict[str, str]] = []

    def pending_query():
        q = (
            select(Job)
            .outerjoin(JobMatch, (JobMatch.job_id == Job.id) & (JobMatch.user_profile_id == profile.id))
            .where(Job.is_active.is_(True), JobMatch.id.is_(None))
        )
        return q

    if job_ids:
        jobs = [j for j in (db.get(Job, i) for i in job_ids) if j is not None]
    else:
        base = select(Job).where(Job.is_active.is_(True)) if force else pending_query()
        jobs = list(db.scalars(base.order_by(Job.posted_at.desc().nulls_last(), Job.created_at.desc()).limit(limit)))
    for job in jobs:
        try:
            with db.begin_nested():
                match, _ = evaluate_job(db, settings, toolkit, job, profile, candidate, force=force)
            db.commit()
            evaluated.append((match, job))
        except Exception as exc:  # isolate per-job failures
            logger.exception("Job evaluation failed", extra={"job_id": str(job.id)})
            failed.append({"job_id": str(job.id), "error": type(exc).__name__})
    remaining = db.scalar(select(func.count()).select_from(pending_query().subquery())) or 0
    return {"evaluated": evaluated, "failed": failed, "remaining": remaining, "candidate": candidate}


# ---- read models ------------------------------------------------------------------------------
def _counts(assessments: list[dict[str, Any]]) -> dict[str, int]:
    skills = [a for a in assessments if a.get("kind") == "skill"]
    return {v.lower(): sum(a.get("verdict") == v for a in skills) for v in ("MATCHED", "PARTIAL", "MISSING", "UNKNOWN")}


def match_summary(match: JobMatch, job: Job, current_pfp: str | None) -> dict[str, Any]:
    """``current_pfp``: fingerprint of the live profile (computed once per request), or None."""
    ex = match.explanation or {}
    stale = bool(
        current_pfp is not None
        and (ex.get("profile_fingerprint") != current_pfp or ex.get("job_fingerprint") != job_fingerprint(job))
    )
    return {
        "job": {
            "id": job.id, "title": job.title, "company_name": job.company_name,
            "location_city": job.location_city, "location_state": job.location_state,
            "work_mode": job.work_mode, "employment_type": job.employment_type,
            "salary_raw": job.salary_raw, "apply_url": job.apply_url, "source": job.source,
            "posted_at": job.posted_at, "is_active": job.is_active,
        },
        "overall_score": float(match.overall_score),
        "label": ex.get("label", "low"),
        "confidence": ex.get("confidence", 0.0),
        "summary": ex.get("summary", ""),
        "skill_score": _f(match.skill_score), "semantic_score": _f(match.semantic_score),
        "experience_score": _f(match.experience_score), "location_score": _f(match.location_score),
        "counts": _counts(ex.get("assessments", [])),
        "top_actions": [a["title"] for a in ex.get("actions", [])[:3]],
        "is_stale": stale, "match_status": match.match_status, "computed_at": match.computed_at,
    }


def match_detail(match: JobMatch, job: Job, current_pfp: str | None) -> dict[str, Any]:
    ex = match.explanation or {}
    data = match_summary(match, job, current_pfp)
    data.update(
        components=ex.get("components", []), assessments=ex.get("assessments", []),
        actions=ex.get("actions", []), warnings=ex.get("warnings", []), meta=ex.get("meta", {}),
    )
    return data


def list_recommendations(
    db: Session, *, min_score: float, limit: int, offset: int, include_inactive: bool
) -> tuple[list[tuple[JobMatch, Job]], int, Candidate | None, UserProfile | None]:
    profile = profile_service.get_profile(db)
    if profile is None:
        return [], 0, None, None
    candidate = build_candidate(profile_service.profile_payload(profile))
    conds = [JobMatch.user_profile_id == profile.id, JobMatch.overall_score >= Decimal(str(min_score))]
    if not include_inactive:
        conds.append(Job.is_active.is_(True))
    total = db.scalar(
        select(func.count(JobMatch.id)).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(*conds)
    ) or 0
    base = select(JobMatch, Job).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(*conds)
    rows = db.execute(
        base.order_by(JobMatch.overall_score.desc(), JobMatch.computed_at.desc(), JobMatch.id).limit(limit).offset(offset)
    ).all()
    return [(m, j) for m, j in rows], total, candidate, profile
