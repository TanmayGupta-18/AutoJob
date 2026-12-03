"""Enable pgvector extension and create foundational schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-04 00:00:00+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.ai.embeddings.config import configured_vector_type

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    vector_type = configured_vector_type()

    # 1. user_profile
    op.create_table(
        "user_profile",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("external_auth_subject", sa.String(length=255), nullable=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("headline", sa.String(length=300), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("location_city", sa.String(length=120), nullable=True),
        sa.Column("location_state", sa.String(length=120), nullable=True),
        sa.Column(
            "country",
            sa.String(length=100),
            server_default=sa.text("'India'"),
            nullable=False,
        ),
        sa.Column(
            "preferred_locations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("work_authorization", sa.String(length=120), nullable=True),
        sa.Column("notice_period_days", sa.Integer(), nullable=True),
        sa.Column("years_of_experience", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column("current_ctc_inr", sa.BigInteger(), nullable=True),
        sa.Column("expected_ctc_inr", sa.BigInteger(), nullable=True),
        sa.Column(
            "links",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding", vector_type, nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_profile")),
        sa.UniqueConstraint("email", name=op.f("uq_user_profile_email")),
    )
    op.create_index(
        op.f("ix_user_profile_external_auth_subject"),
        "user_profile",
        ["external_auth_subject"],
        unique=True,
    )
    op.create_index(
        op.f("ix_user_profile_location_city"),
        "user_profile",
        ["location_city"],
        unique=False,
    )

    # 2. skills
    op.create_table(
        "skills",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("normalized_name", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column(
            "aliases",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding", vector_type, nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skills")),
    )
    op.create_index(op.f("ix_skills_category"), "skills", ["category"], unique=False)
    op.create_index(
        op.f("ix_skills_normalized_name"), "skills", ["normalized_name"], unique=True
    )

    # 3. user_skills
    op.create_table(
        "user_skills",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "proficiency_level",
            sa.String(length=50),
            server_default=sa.text("'intermediate'"),
            nullable=False,
        ),
        sa.Column("years_experience", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column(
            "is_primary",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("last_used_year", sa.Integer(), nullable=True),
        sa.Column("evidence_summary", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_user_skills_skill_id_skills"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_user_skills_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_skills")),
        sa.UniqueConstraint(
            "user_profile_id", "skill_id", name="uq_user_skills_profile_skill"
        ),
    )
    op.create_index(
        op.f("ix_user_skills_skill_id"), "user_skills", ["skill_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_skills_user_profile_id"),
        "user_skills",
        ["user_profile_id"],
        unique=False,
    )

    # 4. jobs
    op.create_table(
        "jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("external_job_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("location_city", sa.String(length=120), nullable=True),
        sa.Column("location_state", sa.String(length=120), nullable=True),
        sa.Column(
            "country",
            sa.String(length=100),
            server_default=sa.text("'India'"),
            nullable=False,
        ),
        sa.Column("work_mode", sa.String(length=50), nullable=True),
        sa.Column("employment_type", sa.String(length=50), nullable=True),
        sa.Column("experience_min_years", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column("experience_max_years", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column("salary_min_inr", sa.BigInteger(), nullable=True),
        sa.Column("salary_max_inr", sa.BigInteger(), nullable=True),
        sa.Column(
            "salary_currency",
            sa.String(length=10),
            server_default=sa.text("'INR'"),
            nullable=False,
        ),
        sa.Column("salary_raw", sa.String(length=200), nullable=True),
        sa.Column("description_text", sa.Text(), nullable=False),
        sa.Column("apply_url", sa.String(length=1000), nullable=True),
        sa.Column(
            "status",
            sa.String(length=50),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding", vector_type, nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "experience_max_years IS NULL OR experience_min_years IS NULL "
            "OR experience_max_years >= experience_min_years",
            name=op.f("ck_jobs_experience_range"),
        ),
        sa.CheckConstraint(
            "salary_max_inr IS NULL OR salary_min_inr IS NULL OR salary_max_inr >= salary_min_inr",
            name=op.f("ck_jobs_salary_range"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("source", "external_job_id", name="uq_jobs_source_external_id"),
    )
    op.create_index(op.f("ix_jobs_company_name"), "jobs", ["company_name"], unique=False)
    op.create_index(
        op.f("ix_jobs_external_job_id"), "jobs", ["external_job_id"], unique=False
    )
    op.create_index(op.f("ix_jobs_is_active"), "jobs", ["is_active"], unique=False)
    op.create_index(op.f("ix_jobs_location_city"), "jobs", ["location_city"], unique=False)
    op.create_index(op.f("ix_jobs_posted_at"), "jobs", ["posted_at"], unique=False)
    op.create_index(op.f("ix_jobs_source"), "jobs", ["source"], unique=False)
    op.create_index(op.f("ix_jobs_status"), "jobs", ["status"], unique=False)
    op.create_index(op.f("ix_jobs_title"), "jobs", ["title"], unique=False)
    op.create_index(op.f("ix_jobs_work_mode"), "jobs", ["work_mode"], unique=False)

    # 5. job_requirements
    op.create_table(
        "job_requirements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("raw_requirement", sa.String(length=300), nullable=False),
        sa.Column(
            "requirement_type",
            sa.String(length=50),
            server_default=sa.text("'required'"),
            nullable=False,
        ),
        sa.Column("min_years", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column(
            "is_mandatory",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_job_requirements_job_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_job_requirements_skill_id_skills"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_requirements")),
        sa.UniqueConstraint(
            "job_id",
            "skill_id",
            "requirement_type",
            name="uq_job_requirements_job_skill_type",
        ),
    )
    op.create_index(
        op.f("ix_job_requirements_job_id"), "job_requirements", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_job_requirements_skill_id"),
        "job_requirements",
        ["skill_id"],
        unique=False,
    )

    # 6. job_matches
    op.create_table(
        "job_matches",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("overall_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("skill_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("semantic_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("experience_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("location_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "match_status",
            sa.String(length=50),
            server_default=sa.text("'suggested'"),
            nullable=False,
        ),
        sa.Column(
            "explanation",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_job_matches_job_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_job_matches_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_matches")),
        sa.UniqueConstraint(
            "user_profile_id", "job_id", name="uq_job_matches_profile_job"
        ),
    )
    op.create_index(op.f("ix_job_matches_job_id"), "job_matches", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_job_matches_match_status"), "job_matches", ["match_status"], unique=False
    )
    op.create_index(
        op.f("ix_job_matches_overall_score"),
        "job_matches",
        ["overall_score"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_matches_user_profile_id"),
        "job_matches",
        ["user_profile_id"],
        unique=False,
    )

    # 7. resumes
    op.create_table(
        "resumes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("target_role", sa.String(length=200), nullable=True),
        sa.Column(
            "is_default",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=50),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_resumes_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
    )
    op.create_index(op.f("ix_resumes_status"), "resumes", ["status"], unique=False)
    op.create_index(
        op.f("ix_resumes_user_profile_id"), "resumes", ["user_profile_id"], unique=False
    )

    # 8. resume_versions
    op.create_table(
        "resume_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("version_label", sa.String(length=120), nullable=True),
        sa.Column("template_name", sa.String(length=100), nullable=True),
        sa.Column(
            "structured_content",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("rendered_text", sa.Text(), nullable=True),
        sa.Column("file_path", sa.String(length=500), nullable=True),
        sa.Column(
            "generation_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding", vector_type, nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name=op.f("fk_resume_versions_resume_id_resumes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_job_id"],
            ["jobs.id"],
            name=op.f("fk_resume_versions_target_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_resume_versions_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_versions")),
        sa.UniqueConstraint(
            "resume_id", "version_number", name="uq_resume_versions_resume_version"
        ),
    )
    op.create_index(
        op.f("ix_resume_versions_resume_id"),
        "resume_versions",
        ["resume_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resume_versions_target_job_id"),
        "resume_versions",
        ["target_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resume_versions_user_profile_id"),
        "resume_versions",
        ["user_profile_id"],
        unique=False,
    )

    # 9. resume_evidence
    op.create_table(
        "resume_evidence",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resume_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("evidence_type", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("organization", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column(
            "verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resume_versions.id"],
            name=op.f("fk_resume_evidence_resume_version_id_resume_versions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_resume_evidence_skill_id_skills"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_resume_evidence_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_evidence")),
    )
    op.create_index(
        op.f("ix_resume_evidence_resume_version_id"),
        "resume_evidence",
        ["resume_version_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resume_evidence_skill_id"),
        "resume_evidence",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resume_evidence_user_profile_id"),
        "resume_evidence",
        ["user_profile_id"],
        unique=False,
    )

    # 10. resume_reviews
    op.create_table(
        "resume_reviews",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resume_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "reviewer_type",
            sa.String(length=50),
            server_default=sa.text("'system'"),
            nullable=False,
        ),
        sa.Column("overall_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("ats_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "criteria_scores",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("feedback_summary", sa.Text(), nullable=True),
        sa.Column(
            "recommendations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_resume_reviews_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resume_versions.id"],
            name=op.f("fk_resume_reviews_resume_version_id_resume_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_reviews")),
    )
    op.create_index(
        op.f("ix_resume_reviews_job_id"), "resume_reviews", ["job_id"], unique=False
    )
    op.create_index(
        op.f("ix_resume_reviews_resume_version_id"),
        "resume_reviews",
        ["resume_version_id"],
        unique=False,
    )

    # 11. applications
    op.create_table(
        "applications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resume_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "current_status",
            sa.String(length=60),
            server_default=sa.text("'saved'"),
            nullable=False,
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("application_channel", sa.String(length=100), nullable=True),
        sa.Column("external_application_ref", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_applications_job_id_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resume_versions.id"],
            name=op.f("fk_applications_resume_version_id_resume_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_applications_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        sa.UniqueConstraint(
            "user_profile_id", "job_id", name="uq_applications_profile_job"
        ),
    )
    op.create_index(
        op.f("ix_applications_applied_at"), "applications", ["applied_at"], unique=False
    )
    op.create_index(
        op.f("ix_applications_current_status"),
        "applications",
        ["current_status"],
        unique=False,
    )
    op.create_index(op.f("ix_applications_job_id"), "applications", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_applications_resume_version_id"),
        "applications",
        ["resume_version_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_applications_user_profile_id"),
        "applications",
        ["user_profile_id"],
        unique=False,
    )

    # 12. application_events
    op.create_table(
        "application_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("from_status", sa.String(length=60), nullable=True),
        sa.Column("to_status", sa.String(length=60), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_application_events_application_id_applications"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_events")),
    )
    op.create_index(
        op.f("ix_application_events_application_id"),
        "application_events",
        ["application_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_events_event_type"),
        "application_events",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_events_occurred_at"),
        "application_events",
        ["occurred_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_events_to_status"),
        "application_events",
        ["to_status"],
        unique=False,
    )

    # 13. market_snapshots
    op.create_table(
        "market_snapshots",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column(
            "role_category",
            sa.String(length=150),
            server_default=sa.text("'all'"),
            nullable=False,
        ),
        sa.Column(
            "location",
            sa.String(length=150),
            server_default=sa.text("'India'"),
            nullable=False,
        ),
        sa.Column(
            "source_scope",
            sa.String(length=150),
            server_default=sa.text("'all'"),
            nullable=False,
        ),
        sa.Column(
            "total_jobs_analyzed",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "summary_metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_market_snapshots")),
        sa.UniqueConstraint(
            "snapshot_date",
            "role_category",
            "location",
            "source_scope",
            name="uq_market_snapshots_scope",
        ),
    )
    op.create_index(
        op.f("ix_market_snapshots_location"),
        "market_snapshots",
        ["location"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_snapshots_role_category"),
        "market_snapshots",
        ["role_category"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_snapshots_snapshot_date"),
        "market_snapshots",
        ["snapshot_date"],
        unique=False,
    )

    # 14. skill_demand_stats
    op.create_table(
        "skill_demand_stats",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "demand_share_pct",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("avg_salary_min_inr", sa.BigInteger(), nullable=True),
        sa.Column("avg_salary_max_inr", sa.BigInteger(), nullable=True),
        sa.Column("trend_delta_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column(
            "breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_skill_demand_stats_skill_id_skills"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["market_snapshots.id"],
            name=op.f("fk_skill_demand_stats_snapshot_id_market_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_demand_stats")),
        sa.UniqueConstraint(
            "snapshot_id", "skill_id", name="uq_skill_demand_stats_snapshot_skill"
        ),
    )
    op.create_index(
        op.f("ix_skill_demand_stats_skill_id"),
        "skill_demand_stats",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_demand_stats_snapshot_id"),
        "skill_demand_stats",
        ["snapshot_id"],
        unique=False,
    )

    # 15. skill_cooccurrence
    op.create_table(
        "skill_cooccurrence",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_a_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_b_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "cooccurrence_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("pmi_score", sa.Numeric(precision=8, scale=4), nullable=True),
        sa.Column("confidence_a_to_b", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("confidence_b_to_a", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "skill_a_id <> skill_b_id",
            name=op.f("ck_skill_cooccurrence_distinct_skills"),
        ),
        sa.ForeignKeyConstraint(
            ["skill_a_id"],
            ["skills.id"],
            name=op.f("fk_skill_cooccurrence_skill_a_id_skills"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_b_id"],
            ["skills.id"],
            name=op.f("fk_skill_cooccurrence_skill_b_id_skills"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["market_snapshots.id"],
            name=op.f("fk_skill_cooccurrence_snapshot_id_market_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_cooccurrence")),
        sa.UniqueConstraint(
            "snapshot_id",
            "skill_a_id",
            "skill_b_id",
            name="uq_skill_cooccurrence_pair",
        ),
    )
    op.create_index(
        op.f("ix_skill_cooccurrence_skill_a_id"),
        "skill_cooccurrence",
        ["skill_a_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_cooccurrence_skill_b_id"),
        "skill_cooccurrence",
        ["skill_b_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_cooccurrence_snapshot_id"),
        "skill_cooccurrence",
        ["snapshot_id"],
        unique=False,
    )

    # 16. skill_gap_analysis
    op.create_table(
        "skill_gap_analysis",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_role", sa.String(length=200), nullable=False),
        sa.Column("readiness_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "missing_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "matched_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "recommendations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["market_snapshots.id"],
            name=op.f("fk_skill_gap_analysis_snapshot_id_market_snapshots"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["target_job_id"],
            ["jobs.id"],
            name=op.f("fk_skill_gap_analysis_target_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_profile_id"],
            ["user_profile.id"],
            name=op.f("fk_skill_gap_analysis_user_profile_id_user_profile"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_gap_analysis")),
    )
    op.create_index(
        op.f("ix_skill_gap_analysis_snapshot_id"),
        "skill_gap_analysis",
        ["snapshot_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_gap_analysis_target_job_id"),
        "skill_gap_analysis",
        ["target_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_gap_analysis_target_role"),
        "skill_gap_analysis",
        ["target_role"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_gap_analysis_user_profile_id"),
        "skill_gap_analysis",
        ["user_profile_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("skill_gap_analysis")
    op.drop_table("skill_cooccurrence")
    op.drop_table("skill_demand_stats")
    op.drop_table("market_snapshots")
    op.drop_table("application_events")
    op.drop_table("applications")
    op.drop_table("resume_reviews")
    op.drop_table("resume_evidence")
    op.drop_table("resume_versions")
    op.drop_table("resumes")
    op.drop_table("job_matches")
    op.drop_table("job_requirements")
    op.drop_table("jobs")
    op.drop_table("user_skills")
    op.drop_table("skills")
    op.drop_table("user_profile")
