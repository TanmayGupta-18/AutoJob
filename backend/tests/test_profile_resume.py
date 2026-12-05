"""Integration coverage for profile editing and private resume review APIs."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from types import SimpleNamespace

from app.modules.profile.service import _match_profile_item
from app.modules.profile.resume_processing import parse_resume

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.session import get_db
from app.main import create_app


@pytest.fixture
def profile_client(
    test_settings: Settings, db_session: Session, tmp_path: Path
) -> TestClient:
    settings = test_settings.model_copy(update={"STORAGE_PATH": tmp_path, "APP_DEBUG": False})
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def make_pdf(text: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=10)
    content = document.tobytes()
    document.close()
    return content


def make_docx(text: str) -> bytes:
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_pdf_upload_extracts_text_and_waits_for_review(
    profile_client: TestClient, tmp_path: Path
) -> None:
    response = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("candidate.pdf", make_pdf(
            "Avery Candidate\navery@example.com\nSkills\nPython, PostgreSQL\nExperience\nBackend Engineer at Northwind"
        ), "text/plain")},
    )
    assert response.status_code == 201, response.text
    resume = response.json()["resume"]
    assert resume["mime_type"] == "application/pdf"
    assert resume["upload_status"] == "PENDING"
    assert resume["extraction"]["source_type"] == "RESUME"
    assert resume["extraction"]["verification_status"] == "UNVERIFIED"
    assert "Avery Candidate" in resume["extraction"]["original_text"]
    assert resume["extraction"]["structured_data"]["profile"]["email"] == "avery@example.com"
    stored_files = list((tmp_path / "resumes").iterdir())
    assert len(stored_files) == 1
    assert stored_files[0].name.endswith(".pdf")
    stored = stored_files[0]
    # POSIX: files are created with mode 0o600 (owner read/write only).
    # Windows does not apply Unix permission bits the same way; still require
    # the file to exist under the private storage root and remain readable by
    # the owner (this process) while the storage API does not expose it publicly.
    import os
    import stat
    import sys

    mode = stored.stat().st_mode
    assert stored.is_file()
    assert os.access(stored, os.R_OK), "owner must be able to read stored resume"
    if sys.platform != "win32":
        assert mode & 0o777 == 0o600, f"expected owner-only mode 0o600, got {oct(mode & 0o777)}"
        assert not (mode & stat.S_IROTH), "resume must not be world-readable"
        assert not (mode & stat.S_IRGRP), "resume must not be group-readable"
    else:
        # On Windows, verify the path is under the private storage resumes dir
        # (not a public/static web path) and content matches the upload.
        assert "resumes" in stored.parts
        assert stored.read_bytes()  # owner can read; file is not empty


def test_docx_upload_extracts_sections(profile_client: TestClient) -> None:
    response = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("resume.docx", make_docx("Morgan Example\nEducation\nBSc | Example University\nProjects\nSearch Tool | Python"), "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    structured = response.json()["resume"]["extraction"]["structured_data"]
    assert structured["profile"]["full_name"] == "Morgan Example"
    assert structured["sections"]["education"][0]["institution"] == "Example University"
    assert structured["sections"]["projects"][0]["title"] == "Search Tool"


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("resume.exe", b"not a document"),
        ("resume.pdf", b"not a PDF"),
        ("resume.docx", b"not a zip archive"),
    ],
)
def test_invalid_uploads_are_rejected_without_storage(
    profile_client: TestClient, tmp_path: Path, filename: str, content: bytes
) -> None:
    response = profile_client.post(
        "/api/v1/profile/resumes/upload", files={"file": (filename, content)}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_resume"
    assert not (tmp_path / "resumes").exists()


def test_scanned_or_empty_text_resume_returns_extraction_error(profile_client: TestClient) -> None:
    response = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("scan.pdf", make_pdf("   "), "application/pdf")},
    )
    assert response.status_code == 422
    assert "No selectable text" in response.json()["error"]["message"]


def test_oversized_upload_is_rejected(profile_client: TestClient) -> None:
    response = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("large.pdf", b"x" * (10 * 1024 * 1024 + 1), "application/pdf")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_profile_edit_skills_and_selected_section_import(profile_client: TestClient) -> None:
    profile_response = profile_client.put(
        "/api/v1/profile",
        json={
            "full_name": "Morgan Example",
            "location_city": "Pune",
            "education": [{"data": {"title": "BSc", "institution": "State University"}}],
        },
    )
    assert profile_response.status_code == 200, profile_response.text
    assert profile_response.json()["field_provenance"]["full_name"] == {
        "source_type": "MANUAL",
        "verification_status": "VERIFIED",
    }
    assert profile_response.json()["sections"]["education"][0]["data"]["title"] == "BSc"

    skills_response = profile_client.put(
        "/api/v1/profile/skills",
        json={"skills": [{"name": "Python", "proficiency_level": "advanced", "years_experience": 4}]},
    )
    assert skills_response.status_code == 200, skills_response.text
    assert skills_response.json()["skills"][0]["name"] == "Python"

    upload = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("skills.pdf", make_pdf("New Person\nSkills\nPython, PostgreSQL\nProjects\nSearch Tool | Python"), "application/pdf")},
    )
    extraction = upload.json()["resume"]["extraction"]
    confirm = profile_client.post(
        f"/api/v1/profile/extractions/{extraction['id']}/confirm",
        json={"sections": ["skills"], "resolutions": {}},
    )
    assert confirm.status_code == 200, confirm.text
    profile = confirm.json()["profile"]
    assert {skill["name"] for skill in profile["skills"]} == {"Python", "PostgreSQL"}
    assert profile["sections"]["projects"] == []
    imported = next(skill for skill in profile["skills"] if skill["name"] == "PostgreSQL")
    assert imported["source_type"] == "USER_CONFIRMED"
    assert imported["verification_status"] == "VERIFIED"


def test_conflicts_must_be_resolved_and_confirmation_records_provenance(
    profile_client: TestClient,
) -> None:
    profile_client.put(
        "/api/v1/profile", json={"full_name": "Taylor Example", "email": "old@example.com"}
    )
    upload = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("conflict.pdf", make_pdf("Taylor Example\nnew@example.com"), "application/pdf")},
    )
    extraction = upload.json()["resume"]["extraction"]
    assert [item["key"] for item in extraction["conflicts"]] == ["profile.email"]
    unresolved = profile_client.post(
        f"/api/v1/profile/extractions/{extraction['id']}/confirm",
        json={"sections": ["profile"]},
    )
    assert unresolved.status_code == 409
    confirmed = profile_client.post(
        f"/api/v1/profile/extractions/{extraction['id']}/confirm",
        json={"sections": ["profile"], "resolutions": {"profile.email": "incoming"}},
    )
    assert confirmed.status_code == 200, confirmed.text
    profile = confirmed.json()["profile"]
    assert profile["email"] == "new@example.com"
    assert profile["field_provenance"]["email"] == {
        "source_type": "USER_CONFIRMED",
        "verification_status": "VERIFIED",
    }
    detail = profile_client.get(f"/api/v1/profile/extractions/{extraction['id']}")
    assert detail.json()["source_type"] == "RESUME"
    assert detail.json()["verification_status"] == "UNVERIFIED"
    assert detail.json()["reviewed_sections"] == ["profile"]
    assert detail.json()["resolutions"] == {"profile.email": "incoming"}


def test_resume_history_reject_and_delete_remove_private_file(
    profile_client: TestClient, tmp_path: Path
) -> None:
    upload = profile_client.post(
        "/api/v1/profile/resumes/upload",
        files={"file": ("../../private.pdf", make_pdf("Sam Example\nsam@example.com"), "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    resume = upload.json()["resume"]
    assert resume["original_filename"] == "private.pdf"
    history = profile_client.get("/api/v1/profile/resumes")
    assert len(history.json()["resumes"]) == 1
    file_path = next((tmp_path / "resumes").iterdir())
    assert file_path.parent == (tmp_path / "resumes").resolve()

    rejected = profile_client.post(
        f"/api/v1/profile/extractions/{resume['extraction']['id']}/reject"
    )
    assert rejected.status_code == 200
    assert profile_client.get("/api/v1/profile/conflicts").status_code == 200

    deleted = profile_client.delete(f"/api/v1/profile/resumes/{resume['id']}")
    assert deleted.status_code == 204
    assert not file_path.exists()
    assert profile_client.get("/api/v1/profile/resumes").json()["resumes"] == []

def test_experience_matching_distinguishes_different_organizations():
    existing = [
        SimpleNamespace(
            data={
                "title": "Project Manager",
                "organization": "Tech Mahindra Ltd",
            }
        )
    ]

    incoming = {
        "title": "Project Manager",
        "organization": "L&T Technology Services Ltd",
    }

    assert _match_profile_item(existing, incoming, "experience") is None


def test_experience_matching_updates_same_organization():
    existing_item = SimpleNamespace(
        data={
            "title": "Project Manager",
            "organization": "Tech Mahindra Ltd",
        }
    )

    incoming = {
        "title": "Project Manager",
        "organization": "Tech Mahindra Ltd",
    }

    assert (
        _match_profile_item([existing_item], incoming, "experience")
        is existing_item
    )


def test_experience_without_organization_does_not_match():
    existing = [
        SimpleNamespace(
            data={
                "title": "Project Manager",
                "organization": "Tech Mahindra Ltd",
            }
        )
    ]

    incoming = {"title": "Project Manager"}

    assert _match_profile_item(existing, incoming, "experience") is None


@pytest.mark.parametrize(
    "experience_text",
    [
        "Software Engineer at Google\nJan 2024 - Present\nBuilt backend services",
        "Software Engineer\nGoogle | Jan 2024 - Present\nBuilt backend services",
        "Software Engineer | Google | Jan 2024 - Present\nBuilt backend services",
    ],
)
def test_resume_parser_supports_common_experience_formats(experience_text: str):
    parsed = parse_resume(f"Experience\n{experience_text}")
    entries = parsed["sections"]["experience"]

    assert len(entries) == 1
    assert entries[0]["title"] == "Software Engineer"
    assert entries[0]["organization"] == "Google"
    assert entries[0]["date_range"] == "Jan 2024 - Present"
    assert "Built backend services" in entries[0]["details"]


@pytest.mark.parametrize(
    "experience_text",
    [
        (
            "Software Engineer at Google\nJan 2024 - Present\nBuilt backend services\n\n"
            "Backend Developer at Microsoft\nJan 2022 - Dec 2023\nMaintained APIs"
        ),
        (
            "Software Engineer\nGoogle | Jan 2024 - Present\nBuilt backend services\n\n"
            "Backend Developer\nMicrosoft | Jan 2022 - Dec 2023\nMaintained APIs"
        ),
        (
            "Software Engineer | Google | Jan 2024 - Present\nBuilt backend services\n\n"
            "Backend Developer | Microsoft | Jan 2022 - Dec 2023\nMaintained APIs"
        ),
    ],
)
def test_resume_parser_keeps_multiple_experience_entries_separate(
    experience_text: str,
):
    parsed = parse_resume(f"Experience\n{experience_text}")
    entries = parsed["sections"]["experience"]

    assert len(entries) == 2
    assert entries[0]["title"] == "Software Engineer"
    assert entries[0]["organization"] == "Google"
    assert entries[1]["title"] == "Backend Developer"
    assert entries[1]["organization"] == "Microsoft"
