"""API contracts for AI job matching and recommendations."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from app.schemas.common import BaseSchema


class MatchJobSummary(BaseSchema):
    id: UUID
    title: str
    company_name: str
    location_city: str | None = None
    location_state: str | None = None
    work_mode: str | None = None
    employment_type: str | None = None
    salary_raw: str | None = None
    apply_url: str | None = None
    source: str
    posted_at: datetime | None = None
    is_active: bool = True


class VerdictCounts(BaseSchema):
    matched: int = 0
    partial: int = 0
    missing: int = 0
    unknown: int = 0


class MatchSummary(BaseSchema):
    job: MatchJobSummary
    overall_score: float
    label: str
    confidence: float
    summary: str
    skill_score: float | None = None
    semantic_score: float | None = None
    experience_score: float | None = None
    location_score: float | None = None
    counts: VerdictCounts
    top_actions: list[str] = Field(default_factory=list)
    is_stale: bool = False
    match_status: str
    computed_at: datetime


class EvidenceSchema(BaseSchema):
    source: str
    label: str
    snippet: str = ""
    similarity: float | None = None


class AssessmentSchema(BaseSchema):
    requirement: str
    kind: str
    importance: str
    verdict: str
    credit: float
    method: str
    confidence: float
    reasoning: str = ""
    evidence: list[EvidenceSchema] = Field(default_factory=list)


class ComponentSchema(BaseSchema):
    name: str
    score: float | None = None
    weight: float
    effective_weight: float = 0.0
    note: str = ""


class ActionSchema(BaseSchema):
    type: str
    priority: str
    title: str
    detail: str
    skills: list[str] = Field(default_factory=list)


class MatchDetail(MatchSummary):
    components: list[ComponentSchema]
    assessments: list[AssessmentSchema]
    actions: list[ActionSchema]
    warnings: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class AIStatus(BaseSchema):
    groq_configured: bool
    openrouter_configured: bool
    embeddings_configured: bool
    embedding_model: str | None = None
    llm_available: bool


class ProfileReadiness(BaseSchema):
    exists: bool
    skills_count: int = 0
    evidence_items: int = 0


class MatchingStatusResponse(BaseSchema):
    ai: AIStatus
    profile: ProfileReadiness


class RecommendationsResponse(BaseSchema):
    items: list[MatchSummary]
    total: int
    limit: int
    offset: int
    profile: ProfileReadiness


class EvaluateJobRequest(BaseSchema):
    force: bool = False
    force_extraction: bool = False


class BatchEvaluateRequest(BaseSchema):
    job_ids: list[UUID] | None = Field(default=None, max_length=50)
    limit: int = Field(default=5, ge=1, le=25)
    force: bool = False


class EvaluationFailure(BaseSchema):
    job_id: str
    error: str


class BatchEvaluateResponse(BaseSchema):
    evaluated: int
    failed: list[EvaluationFailure] = Field(default_factory=list)
    remaining: int
    results: list[MatchSummary]
