"""Add secure resume metadata and verified professional profile sections.

Revision ID: 0002_profile_resume_processing
Revises: 0001_initial_schema
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_profile_resume_processing"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "user_profile", "full_name", existing_type=sa.String(200), nullable=True
    )

    op.add_column("resumes", sa.Column("original_filename", sa.String(255), nullable=True))
    op.add_column("resumes", sa.Column("storage_key", sa.String(80), nullable=True))
    op.create_unique_constraint("uq_resumes_storage_key", "resumes", ["storage_key"])
    op.add_column("resumes", sa.Column("mime_type", sa.String(120), nullable=True))
    op.add_column("resumes", sa.Column("size_bytes", sa.Integer(), nullable=True))
    op.add_column("resumes", sa.Column("sha256", sa.String(64), nullable=True))
    op.create_index("ix_resumes_sha256", "resumes", ["sha256"], unique=False)
    op.add_column(
        "resumes",
        sa.Column(
            "upload_status", sa.String(24), server_default=sa.text("'UPLOADED'"), nullable=False
        ),
    )

    op.add_column(
        "user_skills",
        sa.Column("source_type", sa.String(24), server_default=sa.text("'MANUAL'"), nullable=False),
    )
    op.add_column(
        "user_skills",
        sa.Column(
            "verification_status",
            sa.String(24),
            server_default=sa.text("'UNVERIFIED'"),
            nullable=False,
        ),
    )
    op.add_column("user_skills", sa.Column("source_resume_id", postgresql.UUID(as_uuid=True)))
    op.create_foreign_key(
        "fk_user_skills_source_resume_id_resumes",
        "user_skills",
        "resumes",
        ["source_resume_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_user_skills_source_type"),
        "user_skills",
        "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')",
    )
    op.create_check_constraint(
        op.f("ck_user_skills_verification_status"),
        "user_skills",
        "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
    )

    op.create_table(
        "resume_extractions",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(24), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("source_type", sa.String(24), server_default=sa.text("'RESUME'"), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(24),
            server_default=sa.text("'UNVERIFIED'"),
            nullable=False,
        ),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column(
            "structured_data", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "conflicts", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("parser_version", sa.String(40), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resume_id", name="uq_resume_extractions_resume_id"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'FAILED')",
            name=op.f("ck_resume_extractions_status"),
        ),
        sa.CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')",
            name=op.f("ck_resume_extractions_source_type"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name=op.f("ck_resume_extractions_verification_status"),
        ),
    )
    op.create_table(
        "profile_items",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_type", sa.String(32), nullable=False),
        sa.Column("data", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("verification_status", sa.String(24), nullable=False),
        sa.Column("source_resume_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_extraction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_profile_id"], ["user_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_resume_id"], ["resumes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["source_extraction_id"], ["resume_extractions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "section_type IN ('education', 'experience', 'projects', 'certifications', 'achievements')",
            name=op.f("ck_profile_items_section_type"),
        ),
        sa.CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')",
            name=op.f("ck_profile_items_source_type"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name=op.f("ck_profile_items_verification_status"),
        ),
    )
    op.create_index("ix_profile_items_user_profile_id", "profile_items", ["user_profile_id"])
    op.create_index("ix_profile_items_section_type", "profile_items", ["section_type"])

    op.create_table(
        "profile_field_provenance",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("field_name", sa.String(80), nullable=False),
        sa.Column("value_snapshot", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("verification_status", sa.String(24), nullable=False),
        sa.Column("source_resume_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_extraction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_profile_id"], ["user_profile.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_resume_id"], ["resumes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["source_extraction_id"], ["resume_extractions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_profile_id", "field_name", name="uq_profile_field_provenance"),
        sa.CheckConstraint(
            "source_type IN ('RESUME', 'MANUAL', 'USER_CONFIRMED')",
            name=op.f("ck_profile_field_provenance_source_type"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'REJECTED')",
            name=op.f("ck_profile_field_provenance_verification_status"),
        ),
    )
    op.create_index(
        "ix_profile_field_provenance_user_profile_id",
        "profile_field_provenance",
        ["user_profile_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_profile_field_provenance_user_profile_id", table_name="profile_field_provenance")
    op.drop_table("profile_field_provenance")
    op.drop_index("ix_profile_items_section_type", table_name="profile_items")
    op.drop_index("ix_profile_items_user_profile_id", table_name="profile_items")
    op.drop_table("profile_items")
    op.drop_table("resume_extractions")
    op.drop_constraint("ck_user_skills_verification_status", "user_skills", type_="check")
    op.drop_constraint("ck_user_skills_source_type", "user_skills", type_="check")
    op.drop_constraint("fk_user_skills_source_resume_id_resumes", "user_skills", type_="foreignkey")
    op.drop_column("user_skills", "source_resume_id")
    op.drop_column("user_skills", "verification_status")
    op.drop_column("user_skills", "source_type")
    op.drop_column("resumes", "upload_status")
    op.drop_index("ix_resumes_sha256", table_name="resumes")
    op.drop_column("resumes", "sha256")
    op.drop_column("resumes", "size_bytes")
    op.drop_column("resumes", "mime_type")
    op.drop_constraint("uq_resumes_storage_key", "resumes", type_="unique")
    op.drop_column("resumes", "storage_key")
    op.drop_column("resumes", "original_filename")
    op.alter_column(
        "user_profile", "full_name", existing_type=sa.String(200), nullable=False
    )
