# Project status

## Phase 1 verification (2026-12-04)

| Area | Result | Evidence |
| --- | --- | --- |
| Docker | PASS | `desktop-linux` engine reachable; `docker compose up -d --build` started DB, backend, and frontend. All three containers are up; DB is healthy. Existing `job_assistant_postgres_data` volume remains attached. |
| PostgreSQL and pgvector | PASS | PostgreSQL 16.16 responds; read-only health endpoint passes. `vector` extension 0.8.7 is installed and vector operations pass. Current profile/job row counts are zero. |
| Alembic | PASS | Current and head are both `0001_initial_schema`; `alembic check` reports no new upgrade operations. Backend startup ran `alembic upgrade head`. No downgrade was run because it drops all tables. |
| Backend tests | PASS | 15 passed in the backend's Python 3.12 container environment. Test fixture now forces `APP_DEBUG=false`, preventing the development `.env` debug setting from replacing the expected structured 500 response with a traceback. One Starlette/AnyIO deprecation warning remains. |
| Frontend build and tests | PASS | Production build succeeded. Vitest: 2 files, 5 tests passed. The reported esbuild access error was resolved by running the checks with filesystem access; Vite configuration and dependencies were unchanged. |
| Pages and navigation | PASS | Existing navigation test visits all six other pages; headless Chrome rendered all seven routes and their expected page names. |
| Browser verification | PASS | Headless Chrome loaded `/`, `/jobs`, `/recommendations`, `/skills`, `/resumes`, `/applications`, and `/profile`. |
| API and frontend connectivity | PASS | HTTP 200 from `/api/v1/health`, `/api/v1/health/database`, `/api/v1/health/vector`, and frontend `/`. |
| Responsive layout | PASS (viewport check) | Chrome at 390 x 844 CSS pixels reports document and body width 390px with no elements extending past the viewport. |

The backend requirements are installed in the existing Python 3.12 backend image from `backend/requirements.txt`; backend tests ran there. A local Python 3.15 virtual environment installation was blocked by restricted PyPI network access and is not used for verification. No README existed to update. Phase 2 has not started.

## Startup and checks

From the project root:

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 db backend frontend
```

Health endpoints:

```powershell
Invoke-WebRequest http://localhost:8000/api/v1/health
Invoke-WebRequest http://localhost:8000/api/v1/health/database
Invoke-WebRequest http://localhost:8000/api/v1/health/vector
Invoke-WebRequest http://localhost:5173/
```

Tests:

```powershell
docker compose exec -T backend python -m pytest -q
Set-Location frontend
npm.cmd run build
npm.cmd test
```

Avoid `alembic downgrade` on the persistent application database; the initial migration drops its tables.
