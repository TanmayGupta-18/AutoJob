"""Resume management models: resumes, resume_versions, resume_evidence, resume_reviews."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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
    from app.models.job import Job
    from app.models.profile import Skill, UserProfile


class Resume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Logical resume document belonging to a user profile."""

    __tablename__ = "resumes"

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(80), nullable=True, unique=True)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    upload_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'UPLOADED'")
    )
    target_role: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'draft'"), index=True
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="resumes")
    versions: Mapped[list[ResumeVersion]] = relationship(
        back_populates="resume", cascade="all, delete-orphan"
    )
    extraction: Mapped[ResumeExtraction | None] = relationship(
        back_populates="resume", cascade="all, delete-orphan", uselist=False
    )


class ResumeExtraction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Deterministic extraction output and original text awaiting user review."""

    __tablename__ = "resume_extractions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'FAILED')", name="status"
        ),
        CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')", name="source_type"
        ),
        CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name="verification_status",
        ),
    )

    resume_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False, unique=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'PENDING'")
    )
    source_type: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'RESUME'")
    )
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'UNVERIFIED'")
    )
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    structured_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    conflicts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    reviewed_sections: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    resolutions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    parser_version: Mapped[str] = mapped_column(String(40), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    resume: Mapped[Resume] = relationship(back_populates="extraction")


class ResumeVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable or versioned resume snapshot linked to both profile and target job."""

    __tablename__ = "resume_versions"
    __table_args__ = (
        UniqueConstraint(
            "resume_id", "version_number", name="uq_resume_versions_resume_version"
        ),
    )

    resume_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_job_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    template_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    structured_content: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    rendered_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    generation_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    embedding: Mapped[Any | None] = mapped_column(configured_vector_type(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)

    resume: Mapped[Resume] = relationship(back_populates="versions")
    user_profile: Mapped[UserProfile] = relationship(back_populates="resume_versions")
    target_job: Mapped[Job | None] = relationship(back_populates="resume_versions")
    evidence_items: Mapped[list[ResumeEvidence]] = relationship(
        back_populates="resume_version", cascade="all, delete-orphan"
    )
    reviews: Mapped[list[ResumeReview]] = relationship(
        back_populates="resume_version", cascade="all, delete-orphan"
    )
    applications: Mapped[list[Application]] = relationship(back_populates="resume_version")


class ResumeEvidence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verifiable experience, project, or achievement supporting resume claims."""

    __tablename__ = "resume_evidence"

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("resume_versions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    evidence_type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    organization: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="resume_evidence")
    resume_version: Mapped[ResumeVersion | None] = relationship(back_populates="evidence_items")
    skill: Mapped[Skill | None] = relationship()


class ResumeReview(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Quality or ATS review linked to a resume version and optional target job."""

    __tablename__ = "resume_reviews"

    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("resume_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewer_type: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default=text("'system'")
    )
    overall_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    ats_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    criteria_scores: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    feedback_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendations: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    resume_version: Mapped[ResumeVersion] = relationship(back_populates="reviews")
    job: Mapped[Job | None] = relationship(back_populates="resume_reviews")
