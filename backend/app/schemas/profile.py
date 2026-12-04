"""API contracts for the canonical profile and resume review workflow."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.schemas.common import BaseSchema

SourceType = Literal["RESUME", "MANUAL", "USER_CONFIRMED"]
VerificationStatus = Literal["UNVERIFIED", "VERIFIED", "REJECTED"]
SectionType = Literal[
    "education", "experience", "projects", "certifications", "achievements"
]
ProfileSection = Literal[
    "profile", "education", "experience", "skills", "projects", "certifications",
    "achievements",
]


class ProfessionalItemInput(BaseSchema):
    data: dict[str, str | None] = Field(min_length=1)

    @model_validator(mode="after")
    def require_content(self) -> ProfessionalItemInput:
        if not any(value and value.strip() for value in self.data.values()):
            raise ValueError("At least one non-empty item value is required.")
        return self


class ProfileUpdate(BaseSchema):
    full_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    headline: str | None = Field(default=None, max_length=300)
    summary: str | None = None
    location_city: str | None = Field(default=None, max_length=120)
    location_state: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=100)
    preferred_locations: list[str] | None = None
    work_authorization: str | None = Field(default=None, max_length=120)
    notice_period_days: int | None = Field(default=None, ge=0, le=3650)
    years_of_experience: float | None = Field(default=None, ge=0, le=100)
    current_ctc_inr: int | None = Field(default=None, ge=0)
    expected_ctc_inr: int | None = Field(default=None, ge=0)
    links: dict[str, str] | None = None
    preferences: dict[str, Any] | None = None
    education: list[ProfessionalItemInput] | None = None
    experience: list[ProfessionalItemInput] | None = None
    projects: list[ProfessionalItemInput] | None = None
    certifications: list[ProfessionalItemInput] | None = None
    achievements: list[ProfessionalItemInput] | None = None

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str | None) -> str | None:
        if value is not None and value and ("@" not in value or value.startswith("@")):
            raise ValueError("Enter a valid email address.")
        return value


class SkillInput(BaseSchema):
    name: str = Field(min_length=1, max_length=150)
    proficiency_level: str = Field(default="intermediate", max_length=50)
    years_experience: float | None = Field(default=None, ge=0, le=100)
    is_primary: bool = False

    @field_validator("name")
    @classmethod
    def normalize_skill_name(cls, value: str) -> str:
        return value.strip()


class SkillsUpdate(BaseSchema):
    skills: list[SkillInput] = Field(max_length=200)


class ProvenanceSchema(BaseSchema):
    source_type: SourceType
    verification_status: VerificationStatus


class ProfileItemSchema(ProvenanceSchema):
    id: UUID
    section_type: SectionType
    data: dict[str, Any]
    source_resume_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class SkillSchema(ProvenanceSchema):
    id: UUID
    name: str
    normalized_name: str
    proficiency_level: str
    years_experience: float | None = None
    is_primary: bool
    source_resume_id: UUID | None = None


class ProfileResponse(BaseSchema):
    id: UUID
    full_name: str | None
    email: str | None
    phone: str | None
    headline: str | None
    summary: str | None
    location_city: str | None
    location_state: str | None
    country: str
    preferred_locations: list[str]
    work_authorization: str | None
    notice_period_days: int | None
    years_of_experience: float | None
    current_ctc_inr: int | None
    expected_ctc_inr: int | None
    links: dict[str, Any]
    preferences: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    field_provenance: dict[str, ProvenanceSchema]
    skills: list[SkillSchema]
    sections: dict[str, list[ProfileItemSchema]]


class ExtractionSchema(BaseSchema):
    id: UUID
    status: Literal["PENDING", "CONFIRMED", "REJECTED", "FAILED"]
    source_type: SourceType
    verification_status: VerificationStatus
    original_text: str
    structured_data: dict[str, Any]
    conflicts: list[dict[str, Any]]
    reviewed_sections: list[str]
    resolutions: dict[str, Any]
    parser_version: str
    error_message: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None


class ResumeSchema(BaseSchema):
    id: UUID
    title: str
    original_filename: str | None
    mime_type: str | None
    size_bytes: int | None
    sha256: str | None
    upload_status: str
    target_role: str | None
    created_at: datetime
    updated_at: datetime


class ResumeDetailSchema(ResumeSchema):
    extraction: ExtractionSchema | None = None


class ResumeListSchema(BaseSchema):
    resumes: list[ResumeSchema]


class ResumeUploadResponse(BaseSchema):
    resume: ResumeDetailSchema


class ExtractionConfirm(BaseSchema):
    sections: list[ProfileSection] = Field(default_factory=lambda: ["profile", "education", "experience", "skills", "projects", "certifications", "achievements"])
    resolutions: dict[str, Any] = Field(default_factory=dict)


class ExtractionActionResponse(BaseSchema):
    status: Literal["CONFIRMED", "REJECTED"]
    profile: ProfileResponse | None = None


class ConflictsResponse(BaseSchema):
    conflicts: list[dict[str, Any]]
