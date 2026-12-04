"""Job marketplace models: jobs, job_requirements, and job_matches."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.embeddings.config import configured_vector_type
from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.profile import Skill, UserProfile
    from app.models.resume import ResumeReview, ResumeVersion
    from app.models.skill_intelligence import SkillGapAnalysis


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Discovered job posting. Expired jobs are preserved rather than deleted."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("source", "external_job_id", name="uq_jobs_source_external_id"),
        CheckConstraint(
            "salary_max_inr IS NULL OR salary_min_inr IS NULL OR salary_max_inr >= salary_min_inr",
            name="salary_range",
        ),
        CheckConstraint(
            "experience_max_years IS NULL OR experience_min_years IS NULL "
            "OR experience_max_years >= experience_min_years",
            name="experience_range",
        ),
    )

    source: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    external_job_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    location_city: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    location_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default=text("'India'")
    )
    work_mode: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    employment_type: Mapped[str | None] = mapped_column(String(50), nullable=True)

    experience_min_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    experience_max_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    salary_min_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    salary_max_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    salary_currency: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'INR'")
    )
    salary_raw: Mapped[str | None] = mapped_column(String(200), nullable=True)

    description_text: Mapped[str] = mapped_column(Text, nullable=False)
    apply_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'active'"), index=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), index=True
    )
    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    raw_payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    content_fingerprint: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    also_seen_sources: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    embedding: Mapped[Any | None] = mapped_column(configured_vector_type(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)

    requirements: Mapped[list[JobRequirement]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    matches: Mapped[list[JobMatch]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    resume_versions: Mapped[list[ResumeVersion]] = relationship(back_populates="target_job")
    resume_reviews: Mapped[list[ResumeReview]] = relationship(back_populates="job")
    applications: Mapped[list[Application]] = relationship(back_populates="job")
    skill_gap_analyses: Mapped[list[SkillGapAnalysis]] = relationship(back_populates="target_job")


class JobRequirement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured skill or qualification extracted from a job posting."""

    __tablename__ = "job_requirements"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "skill_id",
            "requirement_type",
            name="uq_job_requirements_job_skill_type",
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    raw_requirement: Mapped[str] = mapped_column(String(300), nullable=False)
    requirement_type: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'required'")
    )
    min_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )

    job: Mapped[Job] = relationship(back_populates="requirements")
    skill: Mapped[Skill | None] = relationship(back_populates="job_requirements")


class JobMatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Computed fit score and rationale between a user profile and a job posting."""

    __tablename__ = "job_matches"
    __table_args__ = (
        UniqueConstraint("user_profile_id", "job_id", name="uq_job_matches_profile_job"),
    )

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    overall_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, index=True)
    skill_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    semantic_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    experience_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    location_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    match_status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'suggested'"), index=True
    )
    explanation: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="job_matches")
    job: Mapped[Job] = relationship(back_populates="matches")
