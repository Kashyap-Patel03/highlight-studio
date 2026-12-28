"""Health and system diagnostics endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.services.ffmpeg_utils import ffmpeg_available

router = APIRouter()


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    ff = ffmpeg_available()
    return {
        "status": "ok" if db_ok and ff["ffmpeg_available"] else "degraded",
        "app": settings.app_name,
        "environment": settings.app_env,
        "database_ok": db_ok,
        "task_runner": settings.task_runner,
        "auth_required": settings.auth_required,
        "ffmpeg": ff,
        "limits": {
            "max_video_duration_minutes": settings.max_video_duration_minutes,
            "max_upload_size_mb": settings.max_upload_size_mb,
            "short_highlight_seconds": settings.short_highlight_seconds,
            "extended_highlight_seconds": settings.extended_highlight_seconds,
        },
        "providers": {
            "stt": settings.stt_provider,
            "vlm": settings.vlm_provider,
            "llm": settings.llm_provider,
        },
    }
