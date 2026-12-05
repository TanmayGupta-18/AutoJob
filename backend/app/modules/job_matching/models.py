"""Internal data contracts for requirement extraction, matching and scoring."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.job_matching.skills import canonical_skill

Verdict = Literal["MATCHED", "PARTIAL", "MISSING", "UNKNOWN"]
Importance = Literal["required", "preferred"]
Method = Literal["exact", "text_mention", "semantic", "llm", "rejected", "rule", "none"]


# ---- job requirements ------------------------------------------------------------------
class SkillRequirement(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    importance: Importance = "required"
    min_years: float | None = Field(default=None, ge=0, le=50)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @property
    def canonical(self) -> str:
        return canonical_skill(self.name)


class QualificationRequirement(BaseModel):
    text: str = Field(min_length=2, max_length=300)
    mandatory: bool = True


class ExtractedRequirements(BaseModel):
    required_skills: list[SkillRequirement] = Field(default_factory=list)
    preferred_skills: list[SkillRequirement] = Field(default_factory=list)
    min_experience_years: float | None = Field(default=None, ge=0, le=50)
    max_experience_years: float | None = Field(default=None, ge=0, le=60)
    qualifications: list[QualificationRequirement] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    seniority: str | None = None
    source: Literal["llm", "heuristic"] = "llm"
    provider: str | None = None

    @property
    def all_skills(self) -> list[SkillRequirement]:
        return [*self.required_skills, *self.preferred_skills]


# ---- candidate -------------------------------------------------------------------------
class CandidateSkill(BaseModel):
    name: str
    canonical: str
    years: float | None = None
    proficiency: str | None = None
    source_type: str = "MANUAL"
    verification_status: str = "UNVERIFIED"


class EvidenceUnit(BaseModel):
    id: str
    kind: Literal["skill", "experience", "project", "education", "certification", "summary"]
    label: str
    text: str


class Candidate(BaseModel):
    skills: list[CandidateSkill] = Field(default_factory=list)
    rejected_skills: set[str] = Field(default_factory=set)
    units: list[EvidenceUnit] = Field(default_factory=list)
    total_years: float | None = None
    headline: str | None = None
    summary: str | None = None
    location_city: str | None = None
    location_state: str | None = None
    preferred_locations: list[str] = Field(default_factory=list)

    @property
    def has_adequate_coverage(self) -> bool:
        """Enough profile content to treat 'no evidence found' as a real signal."""
        narrative = [u for u in self.units if u.kind in ("experience", "project") and len(u.text) >= 40]
        return len(self.skills) >= 3 and len(narrative) >= 1

    @property
    def is_empty(self) -> bool:
        return not self.skills and not self.units


# ---- assessments & scoring -------------------------------------------------------------
class Evidence(BaseModel):
    source: str  # skill | experience | project | education | certification | summary
    label: str
    snippet: str = ""
    similarity: float | None = None


class RequirementAssessment(BaseModel):
    requirement: str
    kind: Literal["skill", "qualification"] = "skill"
    importance: Importance = "required"
    verdict: Verdict = "UNKNOWN"
    credit: float = Field(default=0.0, ge=0, le=1)
    method: Method = "none"
    confidence: float = Field(default=0.0, ge=0, le=1)
    reasoning: str = ""
    evidence: list[Evidence] = Field(default_factory=list)


class ComponentScore(BaseModel):
    name: str
    score: float | None  # 0-100, None when not computable
    weight: float
    effective_weight: float = 0.0
    note: str = ""


class MatchOutcome(BaseModel):
    overall_score: float
    label: Literal["strong", "good", "fair", "low"]
    confidence: float  # share of requirement weight verifiable from profile evidence
    components: list[ComponentScore]
    assessments: list[RequirementAssessment]
    actions: list[dict[str, Any]]
    summary: str
    warnings: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)

    def by_verdict(self, verdict: Verdict) -> list[RequirementAssessment]:
        return [a for a in self.assessments if a.verdict == verdict]
