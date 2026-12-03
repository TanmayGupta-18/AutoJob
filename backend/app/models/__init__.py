"""Centralized SQLAlchemy ORM model exports for Alembic discovery."""

from app.models.application import Application, ApplicationEvent
from app.models.job import Job, JobMatch, JobRequirement
from app.models.profile import Skill, UserProfile, UserSkill
from app.models.resume import Resume, ResumeEvidence, ResumeReview, ResumeVersion
from app.models.skill_intelligence import (
    MarketSnapshot,
    SkillCooccurrence,
    SkillDemandStat,
    SkillGapAnalysis,
)

__all__ = [
    "Application",
    "ApplicationEvent",
    "Job",
    "JobMatch",
    "JobRequirement",
    "MarketSnapshot",
    "Resume",
    "ResumeEvidence",
    "ResumeReview",
    "ResumeVersion",
    "Skill",
    "SkillCooccurrence",
    "SkillDemandStat",
    "SkillGapAnalysis",
    "UserProfile",
    "UserSkill",
]
