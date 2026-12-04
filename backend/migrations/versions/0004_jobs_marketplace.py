"""Add job marketplace fingerprint and multi-source tracking columns.

Revision ID: 0004_jobs_marketplace
Revises: 0003_resume_review_decisions

Additive only — does not modify prior migrations or drop data.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_jobs_marketplace"
down_revision: Union[str, None] = "0003_resume_review_decisions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("content_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "also_seen_sources",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_jobs_content_fingerprint",
        "jobs",
        ["content_fingerprint"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_jobs_content_fingerprint", table_name="jobs")
    op.drop_column("jobs", "also_seen_sources")
    op.drop_column("jobs", "content_fingerprint")
