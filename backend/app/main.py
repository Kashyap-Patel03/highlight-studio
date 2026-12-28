"""AI Highlight Studio FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import ensure_default_user
from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.logging import configure_logging
import app.models  # noqa: F401 - register ORM metadata
from app.services.audio_asset_service import AudioAssetService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.ensure_storage_dirs()

    # Ensure schema exists for SQLite local dev; PostgreSQL production uses Alembic migrations
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        ensure_default_user(db)
        try:
            AudioAssetService().ensure_builtin_assets(db)
        except Exception as exc:
            logger.warning("Could not seed built-in audio assets at startup: %s", exc)
    finally:
        db.close()

    logger.info("AI Highlight Studio started (env=%s, runner=%s)", settings.app_env, settings.task_runner)
    yield
    logger.info("AI Highlight Studio shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Production-oriented AI video analysis and automatic 5-minute / 10-minute "
            "highlight creation studio."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Range", "Accept-Ranges", "Content-Length", "Content-Disposition"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
