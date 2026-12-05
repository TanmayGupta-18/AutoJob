"""Profile and resume business operations, persistence, and provenance."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models import (
    ProfileFieldProvenance,
    ProfileItem,
    Resume,
    ResumeExtraction,
    Skill,
    UserProfile,
    UserSkill,
)
from app.modules.profile.resume_processing import (
    PARSER_VERSION,
    ResumeProcessingError,
    extract_document,
    parse_resume,
    safe_display_filename,
)
from app.schemas.profile import ExtractionConfirm, ProfileUpdate, SkillInput


PROFILE_FIELDS = (
    "full_name", "email", "phone", "headline", "summary", "location_city",
    "location_state", "country", "preferred_locations", "work_authorization",
    "notice_period_days", "years_of_experience", "current_ctc_inr", "expected_ctc_inr",
    "links", "preferences",
)
SECTION_NAMES = ("education", "experience", "projects", "certifications", "achievements")


def get_or_create_profile(db: Session) -> UserProfile:
    profile = db.scalar(
        select(UserProfile)
        .options(selectinload(UserProfile.user_skills), selectinload(UserProfile.professional_items))
        .order_by(UserProfile.created_at, UserProfile.id)
        .limit(1)
    )
    if profile is None:
        profile = UserProfile(full_name=None)
        db.add(profile)
        db.flush()
    return profile


def get_profile(db: Session) -> UserProfile | None:
    return db.scalar(
        select(UserProfile)
        .options(
            selectinload(UserProfile.user_skills).selectinload(UserSkill.skill),
            selectinload(UserProfile.professional_items),
            selectinload(UserProfile.field_provenance),
        )
        .order_by(UserProfile.created_at, UserProfile.id)
        .limit(1)
        .execution_options(populate_existing=True)
    )


def profile_payload(profile: UserProfile) -> dict[str, Any]:
    fields = {field: getattr(profile, field) for field in PROFILE_FIELDS}
    fields["years_of_experience"] = (
        float(profile.years_of_experience) if profile.years_of_experience is not None else None
    )
    fields.update(
        id=profile.id,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
        field_provenance={
            row.field_name: {
                "source_type": row.source_type,
                "verification_status": row.verification_status,
            }
            for row in profile.field_provenance
        },
        skills=[
            {
                "id": row.id,
                "name": row.skill.name,
                "normalized_name": row.skill.normalized_name,
                "proficiency_level": row.proficiency_level,
                "years_experience": (
                    float(row.years_experience) if row.years_experience is not None else None
                ),
                "is_primary": row.is_primary,
                "source_type": row.source_type,
                "verification_status": row.verification_status,
                "source_resume_id": row.source_resume_id,
            }
            for row in profile.user_skills
        ],
        sections={
            section: [
                {
                    "id": row.id,
                    "section_type": row.section_type,
                    "data": row.data,
                    "source_type": row.source_type,
                    "verification_status": row.verification_status,
                    "source_resume_id": row.source_resume_id,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                }
                for row in profile.professional_items
                if row.section_type == section
            ]
            for section in SECTION_NAMES
        },
    )
    return fields


def update_profile(db: Session, update: ProfileUpdate) -> UserProfile:
    profile = get_or_create_profile(db)
    payload = update.model_dump(exclude_unset=True)
    sections = {name: payload.pop(name) for name in SECTION_NAMES if name in payload}
    fields = {name: value for name, value in payload.items() if name in PROFILE_FIELDS}
    for field_name, value in fields.items():
        setattr(profile, field_name, value)
        _upsert_field_provenance(
            db, profile, field_name, value, source_type="MANUAL", status="VERIFIED"
        )
    for section, items in sections.items():
        for row in [item for item in profile.professional_items if item.section_type == section]:
            db.delete(row)
        for item in items or []:
            db.add(
                ProfileItem(
                    user_profile_id=profile.id,
                    section_type=section,
                    data=item["data"],
                    source_type="MANUAL",
                    verification_status="VERIFIED",
                )
            )
    db.commit()
    return get_profile(db) or profile


def update_skills(db: Session, inputs: list[SkillInput]) -> UserProfile:
    profile = get_or_create_profile(db)
    normalized: dict[str, SkillInput] = {}
    for item in inputs:
        key = normalize_skill(item.name)
        if not key:
            raise AppError("Skill names cannot be blank.")
        if key in normalized:
            raise AppError(f"Duplicate skill: {item.name}.")
        normalized[key] = item

    existing = {row.skill.normalized_name: row for row in profile.user_skills}
    for key, row in existing.items():
        if key not in normalized:
            db.delete(row)
    for key, item in normalized.items():
        row = existing.get(key)
        skill = db.scalar(select(Skill).where(Skill.normalized_name == key))
        if skill is None:
            skill = Skill(name=item.name, normalized_name=key)
            db.add(skill)
            db.flush()
        if row is None:
            row = UserSkill(user_profile_id=profile.id, skill_id=skill.id)
            db.add(row)
        row.proficiency_level = item.proficiency_level
        row.years_experience = item.years_experience
        row.is_primary = item.is_primary
        row.source_type = "MANUAL"
        row.verification_status = "VERIFIED"
        row.source_resume_id = None
    db.commit()
    return get_profile(db) or profile


def upload_resume(db: Session, settings: Settings, filename: str | None, content: bytes) -> Resume:
    try:
        display_name = safe_display_filename(filename)
        extension, mime_type, original_text = extract_document(
            display_name, content, settings.MAX_RESUME_UPLOAD_BYTES
        )
    except ResumeProcessingError as exc:
        raise AppError(str(exc), status_code=422, code="invalid_resume") from exc

    storage_key = f"{uuid.uuid4().hex}{extension}"
    path = _store_private_file(settings.STORAGE_PATH, storage_key, content)
    try:
        profile = get_or_create_profile(db)
        resume = Resume(
            user_profile_id=profile.id,
            title=display_name,
            original_filename=display_name,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            upload_status="PENDING",
            status="pending_review",
        )
        db.add(resume)
        db.flush()
        parsed = parse_resume(original_text)
        conflicts = detect_conflicts(db, profile, parsed)
        extraction = ResumeExtraction(
            resume_id=resume.id,
            status="PENDING",
            original_text=original_text,
            structured_data=parsed,
            conflicts=conflicts,
            parser_version=PARSER_VERSION,
        )
        db.add(extraction)
        db.commit()
        db.refresh(resume)
        return resume
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise


def _store_private_file(storage_path: Path, storage_key: str, content: bytes) -> Path:
    root = Path(storage_path).expanduser().resolve()
    directory = (root / "resumes").resolve()
    if directory.parent != root:
        raise AppError("Resume storage configuration is invalid.", status_code=500)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    target = directory / storage_key
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(target, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def remove_resume_file(storage_path: Path, storage_key: str | None) -> None:
    if not storage_key or not re.fullmatch(r"[a-f0-9]{32}\.(pdf|docx)", storage_key):
        return
    root = Path(storage_path).expanduser().resolve()
    target = (root / "resumes" / storage_key).resolve()
    if target.parent == (root / "resumes").resolve():
        target.unlink(missing_ok=True)


def list_resumes(db: Session) -> list[Resume]:
    profile = get_profile(db)
    if profile is None:
        return []
    return list(
        db.scalars(
            select(Resume)
            .where(Resume.user_profile_id == profile.id)
            .order_by(Resume.created_at.desc())
        )
    )


def get_resume(db: Session, resume_id: uuid.UUID) -> Resume:
    profile = get_profile(db)
    if profile is None:
        raise NotFoundError("Resume not found.")
    resume = db.scalar(
        select(Resume)
        .options(selectinload(Resume.extraction))
        .where(Resume.id == resume_id, Resume.user_profile_id == profile.id)
    )
    if resume is None:
        raise NotFoundError("Resume not found.")
    return resume


def delete_resume(db: Session, settings: Settings, resume_id: uuid.UUID) -> None:
    resume = get_resume(db, resume_id)
    storage_key = resume.storage_key
    db.delete(resume)
    db.commit()
    remove_resume_file(settings.STORAGE_PATH, storage_key)


def extraction_for_resume(db: Session, resume_id: uuid.UUID) -> ResumeExtraction:
    resume = get_resume(db, resume_id)
    if resume.extraction is None:
        raise NotFoundError("Resume extraction not found.")
    return resume.extraction


def get_extraction(db: Session, extraction_id: uuid.UUID) -> ResumeExtraction:
    profile = get_profile(db)
    if profile is None:
        raise NotFoundError("Resume extraction not found.")
    extraction = db.scalar(
        select(ResumeExtraction)
        .join(Resume, Resume.id == ResumeExtraction.resume_id)
        .where(
            ResumeExtraction.id == extraction_id,
            Resume.user_profile_id == profile.id,
        )
    )
    if extraction is None:
        raise NotFoundError("Resume extraction not found.")
    return extraction


def detect_conflicts(
    db: Session, profile: UserProfile, parsed: dict[str, Any]
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for field_name, incoming in parsed.get("profile", {}).items():
        existing = getattr(profile, field_name, None)
        if _is_present(existing) and _comparable(existing) != _comparable(incoming):
            conflicts.append(
                {
                    "key": f"profile.{field_name}",
                    "section": "profile",
                    "field": field_name,
                    "existing": existing,
                    "incoming": incoming,
                }
            )

    current_items = list(
        db.scalars(
            select(ProfileItem).where(ProfileItem.user_profile_id == profile.id)
        )
    )
    for section in SECTION_NAMES:
        existing_items = [item for item in current_items if item.section_type == section]
        for index, incoming in enumerate(parsed.get("sections", {}).get(section, [])):
            match = _match_profile_item(existing_items, incoming, section)
            if match is None:
                continue
            for field_name, value in incoming.items():
                if field_name == "source_excerpt" or not _is_present(value):
                    continue
                existing_value = match.data.get(field_name)
                if _is_present(existing_value) and _comparable(existing_value) != _comparable(value):
                    conflicts.append(
                        {
                            "key": f"{section}.{index}.{field_name}",
                            "section": section,
                            "field": field_name,
                            "existing": existing_value,
                            "incoming": value,
                        }
                    )
    return conflicts


def pending_conflicts(db: Session) -> list[dict[str, Any]]:
    profile = get_profile(db)
    if profile is None:
        return []
    rows = db.scalars(
        select(ResumeExtraction)
        .join(Resume, Resume.id == ResumeExtraction.resume_id)
        .where(Resume.user_profile_id == profile.id, ResumeExtraction.status == "PENDING")
        .order_by(ResumeExtraction.created_at.desc())
    )
    result: list[dict[str, Any]] = []
    for extraction in rows:
        resume = extraction.resume
        result.extend(
            {
                **conflict,
                "extraction_id": extraction.id,
                "resume_id": resume.id,
                "filename": resume.original_filename,
            }
            for conflict in extraction.conflicts
        )
    return result


def confirm_extraction(
    db: Session, extraction: ResumeExtraction, request: ExtractionConfirm
) -> UserProfile:
    if extraction.status != "PENDING":
        raise ConflictError("This extraction has already been reviewed.")
    selected = set(request.sections)
    unresolved = [
        conflict["key"]
        for conflict in extraction.conflicts
        if conflict["section"] in selected and conflict["key"] not in request.resolutions
    ]
    if unresolved:
        raise ConflictError(
            "Resolve each selected conflict before confirming the extraction.",
            details={"unresolved_conflicts": unresolved},
        )

    profile = get_or_create_profile(db)
    parsed = extraction.structured_data
    conflicts = {item["key"]: item for item in extraction.conflicts}
    if "profile" in selected:
        for field_name, incoming in parsed.get("profile", {}).items():
            conflict = conflicts.get(f"profile.{field_name}")
            chosen, should_apply = _choose_value(
                incoming, conflict, request.resolutions
            )
            if should_apply:
                setattr(profile, field_name, chosen)
                _upsert_field_provenance(
                    db,
                    profile,
                    field_name,
                    chosen,
                    source_type="USER_CONFIRMED",
                    status="VERIFIED",
                    resume_id=extraction.resume_id,
                    extraction_id=extraction.id,
                )

    for section in SECTION_NAMES:
        if section not in selected:
            continue
        current_items = list(
            db.scalars(
                select(ProfileItem).where(
                    ProfileItem.user_profile_id == profile.id,
                    ProfileItem.section_type == section,
                )
            )
        )
        for index, incoming in enumerate(parsed.get("sections", {}).get(section, [])):
            match = _match_profile_item(current_items, incoming, section)
            if match is None:
                db.add(
                    ProfileItem(
                        user_profile_id=profile.id,
                        section_type=section,
                        data={key: value for key, value in incoming.items() if key != "source_excerpt"},
                        source_type="USER_CONFIRMED",
                        verification_status="VERIFIED",
                        source_resume_id=extraction.resume_id,
                        source_extraction_id=extraction.id,
                    )
                )
                continue
            updated = dict(match.data)
            imported = False
            for field_name, value in incoming.items():
                key = f"{section}.{index}.{field_name}"
                chosen, should_apply = _choose_value(
                    value, conflicts.get(key), request.resolutions
                )
                if should_apply and field_name != "source_excerpt":
                    updated[field_name] = chosen
                    imported = True
            if imported:
                match.data = updated
                match.source_type = "USER_CONFIRMED"
                match.verification_status = "VERIFIED"
                match.source_resume_id = extraction.resume_id
                match.source_extraction_id = extraction.id

    if "skills" in selected:
        for name in parsed.get("sections", {}).get("skills", []):
            key = normalize_skill(name)
            skill = db.scalar(select(Skill).where(Skill.normalized_name == key))
            if skill is None:
                skill = Skill(name=name, normalized_name=key)
                db.add(skill)
                db.flush()
            association = db.scalar(
                select(UserSkill).where(
                    UserSkill.user_profile_id == profile.id, UserSkill.skill_id == skill.id
                )
            )
            if association is None:
                db.add(
                    UserSkill(
                        user_profile_id=profile.id,
                        skill_id=skill.id,
                        source_type="USER_CONFIRMED",
                        verification_status="VERIFIED",
                        source_resume_id=extraction.resume_id,
                    )
                )

    extraction.status = "CONFIRMED"
    extraction.reviewed_sections = list(request.sections)
    extraction.resolutions = request.resolutions
    extraction.reviewed_at = datetime.now(timezone.utc)
    extraction.resume.upload_status = "CONFIRMED"
    db.commit()
    return get_profile(db) or profile


def reject_extraction(extraction: ResumeExtraction, db: Session) -> None:
    if extraction.status != "PENDING":
        raise ConflictError("This extraction has already been reviewed.")
    extraction.status = "REJECTED"
    extraction.verification_status = "REJECTED"
    extraction.reviewed_at = datetime.now(timezone.utc)
    extraction.resume.upload_status = "REJECTED"
    db.commit()


def _upsert_field_provenance(
    db: Session,
    profile: UserProfile,
    field_name: str,
    value: Any,
    *,
    source_type: str,
    status: str,
    resume_id: uuid.UUID | None = None,
    extraction_id: uuid.UUID | None = None,
) -> None:
    provenance = db.scalar(
        select(ProfileFieldProvenance).where(
            ProfileFieldProvenance.user_profile_id == profile.id,
            ProfileFieldProvenance.field_name == field_name,
        )
    )
    if provenance is None:
        provenance = ProfileFieldProvenance(
            user_profile_id=profile.id, field_name=field_name
        )
        db.add(provenance)
    provenance.value_snapshot = json.dumps(value, default=str) if value is not None else None
    provenance.source_type = source_type
    provenance.verification_status = status
    provenance.source_resume_id = resume_id
    provenance.source_extraction_id = extraction_id


def _choose_value(
    incoming: Any, conflict: dict[str, Any] | None, resolutions: dict[str, Any]
) -> tuple[Any, bool]:
    if conflict is None:
        return incoming, True
    resolution = resolutions[conflict["key"]]
    if resolution == "existing":
        return conflict["existing"], False
    if resolution == "incoming":
        return incoming, True
    return resolution, True



def _match_profile_item(
    items: list[ProfileItem],
    incoming: dict[str, Any],
    section: str,
) -> ProfileItem | None:
    identity = _item_identity(incoming, section)
    if not identity:
        return None

    return next(
        (
            item
            for item in items
            if _item_identity(item.data, section) == identity
        ),
        None,
    )


def _item_identity(data: dict[str, Any], section: str = "") -> str:
    title = data.get("title") or data.get("organization") or data.get("institution") or ""

    if section == "experience":
        organization = data.get("organization") or ""
        if not title or not organization:
            return ""
        return f"{normalize_skill(str(title))}::{normalize_skill(str(organization))}"

    return normalize_skill(str(title))



def normalize_skill(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def _is_present(value: Any) -> bool:
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _comparable(value: Any) -> str:
    return normalize_skill(str(value))
