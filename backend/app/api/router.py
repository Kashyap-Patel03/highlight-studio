"""Top-level API router aggregating all feature route modules."""
from fastapi import APIRouter

from app.api.routes import assets, auth, dashboard, exports, health, highlights, jobs, videos

api_router = APIRouter()
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Auth"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(videos.router, prefix="/videos", tags=["Videos"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["Jobs"])
api_router.include_router(highlights.router, tags=["Highlights"])
api_router.include_router(exports.router, tags=["Exports"])
api_router.include_router(assets.router, prefix="/assets", tags=["Audio Assets"])
