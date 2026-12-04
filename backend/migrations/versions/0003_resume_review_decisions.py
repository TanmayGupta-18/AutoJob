"""Persist per-section resume review decisions.

Revision ID: 0003_resume_review_decisions
Revises: 0002_profile_resume_processing
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_resume_review_decisions"
down_revision: Union[str, None] = "0002_profile_resume_processing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resume_extractions",
        sa.Column(
            "reviewed_sections",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "resume_extractions",
        sa.Column(
            "resolutions",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("resume_extractions", "resolutions")
    op.drop_column("resume_extractions", "reviewed_sections")
