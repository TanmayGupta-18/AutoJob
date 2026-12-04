"""Skill intelligence and market analytics models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.profile import Skill, UserProfile


class MarketSnapshot(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Point-in-time market aggregation scope (date, role category, location, source)."""

    __tablename__ = "market_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date",
            "role_category",
            "location",
            "source_scope",
            name="uq_market_snapshots_scope",
        ),
    )

    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    role_category: Mapped[str] = mapped_column(
        String(150), nullable=False, server_default=text("'all'"), index=True
    )
    location: Mapped[str] = mapped_column(
        String(150), nullable=False, server_default=text("'India'"), index=True
    )
    source_scope: Mapped[str] = mapped_column(
        String(150), nullable=False, server_default=text("'all'")
    )
    total_jobs_analyzed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    summary_metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    demand_stats: Mapped[list[SkillDemandStat]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )
    cooccurrences: Mapped[list[SkillCooccurrence]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )
    gap_analyses: Mapped[list[SkillGapAnalysis]] = relationship(back_populates="snapshot")


class SkillDemandStat(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Demand metrics for a skill within a specific market snapshot."""

    __tablename__ = "skill_demand_stats"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_id", "skill_id", name="uq_skill_demand_stats_snapshot_skill"
        ),
    )

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("market_snapshots.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    demand_share_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("0")
    )
    avg_salary_min_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    avg_salary_max_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    trend_delta_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    snapshot: Mapped[MarketSnapshot] = relationship(back_populates="demand_stats")
    skill: Mapped[Skill] = relationship(back_populates="demand_stats")


class SkillCooccurrence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pairwise skill co-occurrence statistics within a market snapshot."""

    __tablename__ = "skill_cooccurrence"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_id",
            "skill_a_id",
            "skill_b_id",
            name="uq_skill_cooccurrence_pair",
        ),
        CheckConstraint(
            "skill_a_id <> skill_b_id",
            name="distinct_skills",
        ),
    )

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("market_snapshots.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_a_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_b_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cooccurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    pmi_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    confidence_a_to_b: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    confidence_b_to_a: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)

    snapshot: Mapped[MarketSnapshot] = relationship(back_populates="cooccurrences")
    skill_a: Mapped[Skill] = relationship(foreign_keys=[skill_a_id])
    skill_b: Mapped[Skill] = relationship(foreign_keys=[skill_b_id])


class SkillGapAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Computed skill gap analysis for a user profile against a target role or job."""

    __tablename__ = "skill_gap_analysis"

    user_profile_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profile.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("market_snapshots.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    target_job_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    target_role: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    readiness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    missing_skills: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    matched_skills: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    recommendations: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user_profile: Mapped[UserProfile] = relationship(back_populates="skill_gap_analyses")
    snapshot: Mapped[MarketSnapshot | None] = relationship(back_populates="gap_analyses")
    target_job: Mapped[Job | None] = relationship(back_populates="skill_gap_analyses")
