"""User profile, skills, and user_skills SQLAlchemy models."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.embeddings.config import configured_vector_type
from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.job import JobMatch, JobRequirement
    from app.models.resume import Resume, ResumeEvidence, ResumeVersion
    from app.models.skill_intelligence import SkillDemandStat, SkillGapAnalysis


class UserProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Candidate profile (single-user initially, auth-ready via external_auth_subject)."""

    __tablename__ = "user_profile"

    external_auth_subject: Mapped[str | None] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True, unique=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(300), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    location_city: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    location_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default=text("'India'")
    )
    preferred_locations: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    work_authorization: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notice_period_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    years_of_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    current_ctc_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expected_ctc_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    links: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    preferences: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    embedding: Mapped[Any | None] = mapped_column(configured_vector_type(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user_skills: Mapped[list[UserSkill]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    professional_items: Mapped[list[ProfileItem]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    field_provenance: Mapped[list[ProfileFieldProvenance]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    job_matches: Mapped[list[JobMatch]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    resumes: Mapped[list[Resume]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    resume_versions: Mapped[list[ResumeVersion]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    resume_evidence: Mapped[list[ResumeEvidence]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    applications: Mapped[list[Application]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )
    skill_gap_analyses: Mapped[list[SkillGapAnalysis]] = relationship(
        back_populates="user_profile", cascade="all, delete-orphan"
    )


class Skill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical skill catalog shared across user profiles, jobs, and analytics."""

    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    normalized_name: Mapped[str] = mapped_column(
        String(150), nullable=False, unique=True, index=True
    )
    category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    aliases: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    embedding: Mapped[Any | None] = mapped_column(configured_vector_type(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user_skills: Mapped[list[UserSkill]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )
    job_requirements: Mapped[list[JobRequirement]] = relationship(back_populates="skill")
    demand_stats: Mapped[list[SkillDemandStat]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )


class UserSkill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Association between a user profile and a normalized skill."""

    __tablename__ = "user_skills"
    __table_args__ = (
        UniqueConstraint("user_profile_id", "skill_id", name="uq_user_skills_profile_skill"),
        CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')", name="source_type"
        ),
        CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name="verification_status",
        ),
    )

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    proficiency_level: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'intermediate'")
    )
    years_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    last_used_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'MANUAL'")
    )
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'UNVERIFIED'")
    )
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="user_skills")
    skill: Mapped[Skill] = relationship(back_populates="user_skills")


class ProfileItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured professional profile section item with explicit provenance."""

    __tablename__ = "profile_items"
    __table_args__ = (
        CheckConstraint(
            "section_type IN ('education', 'experience', 'projects', 'certifications', 'achievements')",
            name="section_type",
        ),
        CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')", name="source_type"
        ),
        CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name="verification_status",
        ),
    )

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    section_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False)
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    source_extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resume_extractions.id", ondelete="SET NULL"),
        nullable=True
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="professional_items")


class ProfileFieldProvenance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Latest provenance and verification state for a canonical profile field."""

    __tablename__ = "profile_field_provenance"
    __table_args__ = (
        UniqueConstraint("user_profile_id", "field_name", name="uq_profile_field_provenance"),
        CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')", name="source_type"
        ),
        CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name="verification_status",
        ),
    )

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    field_name: Mapped[str] = mapped_column(String(80), nullable=False)
    value_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False)
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    source_extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resume_extractions.id", ondelete="SET NULL"),
        nullable=True
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="field_provenance")
