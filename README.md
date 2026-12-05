# AI Job Assistant

Phase 1 provides the application shell, PostgreSQL with pgvector, and health checks. Phase 2 adds the single-user master profile, private PDF/DOCX upload, deterministic text extraction, and user-reviewed profile import. The existing FastAPI, SQLAlchemy, Alembic, React, TypeScript, and Vite stack is unchanged.

## Run locally with Docker Compose

From the repository root:

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 db backend frontend
```

Open `http://localhost:5173`. The API docs are at `http://localhost:8000/docs`. The backend startup command runs `alembic upgrade head`; Phase 2 migration `0002_profile_resume_processing` is additive and does not drop existing Phase 1 tables or rows.

The named PostgreSQL volume is `job_assistant_postgres_data`. Keep it when stopping or rebuilding services. Do not use `docker compose down -v` for routine maintenance.

## Profile and resume workflow

Resume files are limited to PDF and DOCX, with a 10 MB default limit (`MAX_RESUME_UPLOAD_BYTES`). The backend checks file signatures/package structure, ignores the supplied MIME type for trust decisions, assigns a generated storage key, and stores files under `STORAGE_PATH/resumes` with private permissions. Compose mounts this location at the repository's `storage` directory. Files are not exposed as static assets and there is no file-download API.

PyMuPDF extracts selectable PDF text and python-docx reads DOCX text. The deterministic parser looks for contact details and common section headings and retains the original extracted text. Scanned PDFs requiring OCR are rejected with an explanatory error. No LLM or external extraction service is called. Extracted fields are stored as `RESUME` / `UNVERIFIED` until reviewed. The user can select sections, resolve conflicts by keeping the current value, choosing the resume value, or entering a replacement, then confirm or reject the import.

Manual profile updates and skills are stored in the same master profile used by future matching. Profile section items, profile fields, and skills record source and verification state. Resume uploads and extraction history are linked to the profile; deleting a resume also removes its private file.

## API

All routes are versioned under `/api/v1`:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/profile` | Read the master profile, skills, sections, and provenance |
| `PUT` | `/profile` | Create or update profile fields and supplied professional sections |
| `PUT` | `/profile/skills` | Replace the profile's skill list |
| `POST` | `/profile/resumes/upload` | Upload and extract one PDF or DOCX (`multipart/form-data`, field `file`) |
| `GET` | `/profile/resumes` | List resume history |
| `GET` | `/profile/resumes/{id}` | Read resume metadata and extraction |
| `DELETE` | `/profile/resumes/{id}` | Delete resume metadata, extraction, and stored file |
| `GET` | `/profile/extractions/{id}` | Read extracted text, structured fields, and conflicts |
| `POST` | `/profile/extractions/{id}/confirm` | Confirm selected sections; body has `sections` and conflict `resolutions` |
| `POST` | `/profile/extractions/{id}/reject` | Reject an unreviewed extraction |
| `GET` | `/profile/conflicts` | List conflicts from pending extractions |

Errors use the Phase 1 structured error envelope. Upload validation returns 413 for oversized files and 422 for unsupported, malformed, encrypted, or textless documents. Conflicts requiring a decision return 409.

## Database and dependencies

The migration reuses `user_profile`, `skills`, `user_skills`, and `resumes`. It adds `resume_extractions`, `profile_items`, and `profile_field_provenance`, and adds upload metadata and skill provenance columns. It relaxes `user_profile.full_name` to nullable so an upload can be attached to an otherwise empty profile without inventing a name.

`backend/requirements.txt` pins `python-multipart`, PyMuPDF, and python-docx for multipart upload and document parsing. `STORAGE_PATH` defaults to `./storage`; `MAX_RESUME_UPLOAD_BYTES` defaults to 10 MiB.

## Verification

```powershell
docker compose exec -T backend python -m pytest -q
Set-Location frontend
npm.cmd run build
npm.cmd test
```

Backend tests use the Compose PostgreSQL database and roll back their fixture transactions. Frontend tests mock the API service. Phase 1 navigation and health tests remain in the suite.

## Phase 4 — AI job matching & recommendations

No new migration: matching reuses `job_requirements`, `job_matches`, `skill_gap_analysis` and the existing pgvector columns.

1. Add `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` to `.env` (see `.env.example`). Without them the app still works in reduced mode (keyword/rule matching).
2. `docker compose up -d --build` (never `down -v`).
3. Tests: `docker compose exec -T backend python -m pytest -q` and `docker compose exec -T frontend npm test`.
4. Open `http://localhost:5173/recommendations` → **Find matches**. API docs: `http://localhost:8000/docs` (`/api/v1/matching/*`).

Key behaviour: requirements the profile gives no evidence for are **UNKNOWN**, not gaps. `MISSING` only comes from a rejected skill, a confident LLM verdict or fully unrelated evidence on a filled-in profile, or a clearly lower degree level.
