"""Versioned APIs for profile editing, private resume uploads, and review."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.deps import AppSettings, DBSession
from app.core.exceptions import AppError
from app.models import Resume, ResumeExtraction
from app.modules.profile import service
from app.schemas.profile import (
    ConflictsResponse,
    ExtractionActionResponse,
    ExtractionConfirm,
    ExtractionSchema,
    ProfileResponse,
    ProfileUpdate,
    ResumeDetailSchema,
    ResumeListSchema,
    ResumeSchema,
    ResumeUploadResponse,
    SkillsUpdate,
)

router = APIRouter(prefix="/profile", tags=["Profile & Resumes"])


def _resume_payload(resume: Resume, include_extraction: bool = False) -> dict:
    payload = {
        "id": resume.id,
        "title": resume.title,
        "original_filename": resume.original_filename,
        "mime_type": resume.mime_type,
        "size_bytes": resume.size_bytes,
        "sha256": resume.sha256,
        "upload_status": resume.upload_status,
        "target_role": resume.target_role,
        "created_at": resume.created_at,
        "updated_at": resume.updated_at,
    }
    if include_extraction:
        extraction = resume.extraction
        payload["extraction"] = (
            {
                "id": extraction.id,
                "status": extraction.status,
                "source_type": extraction.source_type,
                "verification_status": extraction.verification_status,
                "original_text": extraction.original_text,
                "structured_data": extraction.structured_data,
                "conflicts": extraction.conflicts,
                "reviewed_sections": extraction.reviewed_sections,
                "resolutions": extraction.resolutions,
                "parser_version": extraction.parser_version,
                "error_message": extraction.error_message,
                "created_at": extraction.created_at,
                "reviewed_at": extraction.reviewed_at,
            }
            if extraction
            else None
        )
    return payload


def _extraction_payload(extraction: ResumeExtraction) -> dict:
    return {
        "id": extraction.id,
        "status": extraction.status,
        "source_type": extraction.source_type,
        "verification_status": extraction.verification_status,
        "original_text": extraction.original_text,
        "structured_data": extraction.structured_data,
        "conflicts": extraction.conflicts,
        "reviewed_sections": extraction.reviewed_sections,
        "resolutions": extraction.resolutions,
        "parser_version": extraction.parser_version,
        "error_message": extraction.error_message,
        "created_at": extraction.created_at,
        "reviewed_at": extraction.reviewed_at,
    }


@router.get("", response_model=ProfileResponse | None, summary="Get the master profile")
def read_profile(db: DBSession) -> dict | None:
    profile = service.get_profile(db)
    return service.profile_payload(profile) if profile else None


@router.put("", response_model=ProfileResponse, summary="Create or update the master profile")
def put_profile(update: ProfileUpdate, db: DBSession) -> dict:
    return service.profile_payload(service.update_profile(db, update))


@router.put("/skills", response_model=ProfileResponse, summary="Replace profile skills")
def put_skills(update: SkillsUpdate, db: DBSession) -> dict:
    return service.profile_payload(service.update_skills(db, update.skills))


@router.post(
    "/resumes/upload",
    response_model=ResumeUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and extract a PDF or DOCX resume",
)
async def upload_resume(
    db: DBSession,
    settings: AppSettings,
    file: UploadFile = File(...),
) -> dict:
    content = await file.read(settings.MAX_RESUME_UPLOAD_BYTES + 1)
    if len(content) > settings.MAX_RESUME_UPLOAD_BYTES:
        raise AppError(
            f"The file exceeds the {settings.MAX_RESUME_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            code="file_too_large",
        )
    resume = service.upload_resume(db, settings, file.filename, content)
    return {"resume": _resume_payload(resume, include_extraction=True)}


@router.get("/resumes", response_model=ResumeListSchema, summary="List uploaded resumes")
def read_resumes(db: DBSession) -> dict:
    return {"resumes": [_resume_payload(row) for row in service.list_resumes(db)]}


@router.get(
    "/resumes/{resume_id}", response_model=ResumeDetailSchema, summary="Get a resume and extraction"
)
def read_resume(resume_id: UUID, db: DBSession) -> dict:
    return _resume_payload(service.get_resume(db, resume_id), include_extraction=True)


@router.delete(
    "/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a resume"
)
def remove_resume(resume_id: UUID, db: DBSession, settings: AppSettings) -> Response:
    service.delete_resume(db, settings, resume_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/extractions/{extraction_id}",
    response_model=ExtractionSchema,
    summary="Get extracted resume information",
)
def read_extraction(extraction_id: UUID, db: DBSession) -> dict:
    return _extraction_payload(service.get_extraction(db, extraction_id))


@router.post(
    "/extractions/{extraction_id}/confirm",
    response_model=ExtractionActionResponse,
    summary="Confirm selected extracted profile information",
)
def confirm_extraction(
    extraction_id: UUID, request: ExtractionConfirm, db: DBSession
) -> dict:
    extraction = service.get_extraction(db, extraction_id)
    profile = service.confirm_extraction(db, extraction, request)
    return {"status": "CONFIRMED", "profile": service.profile_payload(profile)}


@router.post(
    "/extractions/{extraction_id}/reject",
    response_model=ExtractionActionResponse,
    summary="Reject extracted resume information",
)
def reject_extraction(extraction_id: UUID, db: DBSession) -> dict:
    extraction = service.get_extraction(db, extraction_id)
    service.reject_extraction(extraction, db)
    return {"status": "REJECTED", "profile": None}


@router.get("/conflicts", response_model=ConflictsResponse, summary="List pending profile conflicts")
def read_conflicts(db: DBSession) -> dict:
    return {"conflicts": service.pending_conflicts(db)}
