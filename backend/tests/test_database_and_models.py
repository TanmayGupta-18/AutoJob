"""Tests for SQLAlchemy models, Alembic migrations, and database constraints."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database.base import Base
from app.models import (
    Application,
    ApplicationEvent,
    Job,
    JobMatch,
    MarketSnapshot,
    Resume,
    ResumeVersion,
    Skill,
    SkillCooccurrence,
    UserProfile,
    UserSkill,
)

EXPECTED_TABLES = {
    "user_profile",
    "skills",
    "user_skills",
    "jobs",
    "job_requirements",
    "job_matches",
    "resumes",
    "resume_versions",
    "resume_evidence",
    "resume_reviews",
    "applications",
    "application_events",
    "market_snapshots",
    "skill_demand_stats",
    "skill_cooccurrence",
    "skill_gap_analysis",
    "profile_items",
    "profile_field_provenance",
    "resume_extractions",
}


def test_all_expected_sqlalchemy_models_load() -> None:
    registered_tables = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES.issubset(registered_tables)
    for table_name in EXPECTED_TABLES:
        table = Base.metadata.tables[table_name]
        pk_cols = [col.name for col in table.primary_key.columns]
        assert pk_cols == ["id"], f"{table_name} must use 'id' as primary key"


def test_alembic_migrations_applied_and_match_models(db_engine: Engine) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", str(db_engine.url.render_as_string(hide_password=False)))

    command.upgrade(alembic_cfg, "head")

    inspector = inspect(db_engine)
    db_tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(db_tables)

    with db_engine.connect() as conn:
        alembic_version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert alembic_version == "0004_jobs_marketplace"
        # Prior revisions remain part of the linear history (0001 → 0004).
        versions_dir = backend_dir / "migrations" / "versions"
        revision_files = sorted(path.name for path in versions_dir.glob("*.py"))
        assert "0001_initial_schema.py" in revision_files
        assert "0002_profile_resume_processing.py" in revision_files
        assert "0003_resume_review_decisions.py" in revision_files
        assert "0004_jobs_marketplace.py" in revision_files

        mc = MigrationContext.configure(conn, opts={"compare_type": True})
        diffs = compare_metadata(mc, Base.metadata)
        assert diffs == [], f"Schema drift detected between models and migrations: {diffs}"


def test_unique_job_source_and_external_id_constraint(db_session: Session) -> None:
    job1 = Job(
        source="naukri",
        external_job_id="NK-1001",
        title="Backend Python Engineer",
        company_name="Acme India Pvt Ltd",
        description_text="Build APIs in FastAPI and PostgreSQL.",
    )
    db_session.add(job1)
    db_session.flush()

    duplicate_job = Job(
        source="naukri",
        external_job_id="NK-1001",
        title="Backend Python Engineer (Duplicate)",
        company_name="Acme India Pvt Ltd",
        description_text="Duplicate external ID for same source.",
    )
    db_session.add(duplicate_job)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_job_salary_and_experience_check_constraints(db_session: Session) -> None:
    bad_salary_job = Job(
        source="linkedin",
        external_job_id="LI-2001",
        title="Platform Engineer",
        company_name="Bengaluru Tech",
        description_text="Platform engineering role.",
        salary_min_inr=3000000,
        salary_max_inr=2000000,
    )
    db_session.add(bad_salary_job)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_profile_skills_resume_versions_and_application_history(db_session: Session) -> None:
    profile = UserProfile(
        full_name="Aarav Sharma",
        email="aarav.test@example.in",
        location_city="Bengaluru",
        location_state="Karnataka",
        preferred_locations=["Bengaluru", "Pune", "Remote"],
        notice_period_days=30,
        current_ctc_inr=1800000,
        expected_ctc_inr=2500000,
    )
    skill = Skill(name="Python", normalized_name="python", category="language")
    job = Job(
        source="instahyre",
        external_job_id="IH-9001",
        title="Senior Python Developer",
        company_name="FinTech India",
        location_city="Bengaluru",
        work_mode="hybrid",
        description_text="FastAPI, PostgreSQL, pgvector.",
    )
    db_session.add_all([profile, skill, job])
    db_session.flush()

    user_skill = UserSkill(
        user_profile_id=profile.id,
        skill_id=skill.id,
        proficiency_level="expert",
        years_experience=Decimal("4.5"),
        is_primary=True,
    )
    match = JobMatch(
        user_profile_id=profile.id,
        job_id=job.id,
        overall_score=Decimal("88.50"),
        explanation={"matched_skills": ["python"]},
    )
    resume = Resume(user_profile_id=profile.id, title="Backend Master Resume", is_default=True)
    db_session.add_all([user_skill, match, resume])
    db_session.flush()

    version = ResumeVersion(
        resume_id=resume.id,
        user_profile_id=profile.id,
        target_job_id=job.id,
        version_number=1,
        version_label="Tailored for FinTech India",
        structured_content={"summary": "Backend engineer specializing in Python and FastAPI."},
    )
    db_session.add(version)
    db_session.flush()

    application = Application(
        user_profile_id=profile.id,
        job_id=job.id,
        resume_version_id=version.id,
        current_status="applied",
        applied_at=datetime.now(timezone.utc),
        application_channel="instahyre",
    )
    db_session.add(application)
    db_session.flush()

    event = ApplicationEvent(
        application_id=application.id,
        event_type="status_change",
        from_status="saved",
        to_status="applied",
        notes="Submitted tailored v1 resume.",
    )
    db_session.add(event)
    db_session.flush()

    db_session.refresh(application)
    assert len(application.events) == 1
    assert application.events[0].to_status == "applied"
    assert version.target_job_id == job.id
    assert version.user_profile_id == profile.id

    # Duplicate user_skill for same profile + skill must fail
    dup_user_skill = UserSkill(user_profile_id=profile.id, skill_id=skill.id)
    db_session.add(dup_user_skill)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_skill_cooccurrence_distinct_skills_constraint(db_session: Session) -> None:
    snapshot = MarketSnapshot(
        snapshot_date=date(2026, 12, 1),
        role_category="backend",
        location="Bengaluru",
        source_scope="all",
    )
    skill = Skill(name="FastAPI", normalized_name="fastapi", category="framework")
    db_session.add_all([snapshot, skill])
    db_session.flush()

    invalid_pair = SkillCooccurrence(
        snapshot_id=snapshot.id,
        skill_a_id=skill.id,
        skill_b_id=skill.id,
        cooccurrence_count=5,
    )
    db_session.add(invalid_pair)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
