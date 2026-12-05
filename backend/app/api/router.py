"""Root API v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes.health import router as health_router
from app.api.routes.profile import router as profile_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.matching import router as matching_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(profile_router)
api_v1_router.include_router(jobs_router)
api_v1_router.include_router(matching_router)
