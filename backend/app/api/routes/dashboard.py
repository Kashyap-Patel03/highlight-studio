"""Dashboard stats endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.export import ExportFile
from app.models.scene import Scene
from app.models.user import User
from app.models.video import Video
from app.schemas.video import DashboardStatsResponse, VideoSummaryResponse

router = APIRouter()


@router.get("/stats", response_model=DashboardStatsResponse)
def dashboard_stats(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(Video).filter(Video.user_id == user.id)
    total_uploaded = q.count()
    completed = q.filter(Video.status.in_(["completed", "analyzed"])).count()
    processing = q.filter(Video.status.in_(["processing", "rendering", "queued"])).count()
    failed = q.filter(Video.status == "failed").count()

    total_exports = (
        db.query(ExportFile)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(Video.user_id == user.id, ExportFile.status.in_(["completed", "completed_with_warnings"]))
        .count()
    )
    total_scenes = (
        db.query(func.count(Scene.id))
        .join(Video, Scene.video_id == Video.id)
        .filter(Video.user_id == user.id)
        .scalar()
        or 0
    )

    recent_rows = q.order_by(Video.created_at.desc()).limit(8).all()
    recent_items: list[VideoSummaryResponse] = []
    for v in recent_rows:
        scene_count = db.query(func.count(Scene.id)).filter(Scene.video_id == v.id).scalar() or 0
        recent_items.append(
            VideoSummaryResponse(
                id=v.id,
                title=v.title,
                original_filename=v.original_filename,
                mime_type=v.mime_type,
                file_size_bytes=v.file_size_bytes,
                duration_seconds=v.duration_seconds,
                width=v.width,
                height=v.height,
                fps=v.fps,
                video_codec=v.video_codec,
                audio_codec=v.audio_codec,
                has_audio=v.has_audio,
                category=v.category,
                status=v.status,
                error_message=v.error_message,
                rights_confirmed=v.rights_confirmed,
                poster_url=f"/api/videos/{v.id}/poster" if v.poster_path else None,
                stream_url=f"/api/videos/{v.id}/stream",
                scene_count=scene_count,
                created_at=v.created_at,
                updated_at=v.updated_at,
            )
        )

    return DashboardStatsResponse(
        total_uploaded=total_uploaded,
        completed_projects=completed,
        processing_projects=processing,
        failed_projects=failed,
        total_exports=total_exports,
        total_scenes_analyzed=int(total_scenes),
        recent_videos=recent_items,
    )
