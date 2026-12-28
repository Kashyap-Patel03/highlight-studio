"""Export rendering trigger, download history, range streaming, download, and license manifest endpoints."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_video
from app.api.routes.videos import _stream_file_with_range
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.models.export import ExportFile
from app.models.highlight import Highlight
from app.models.job import ProcessingJob
from app.models.user import User
from app.models.video import Video
from app.schemas.export import ExportFileResponse, GenerateExportsRequest
from app.schemas.job import ProcessingJobResponse
from app.services.storage_cleanup_service import StorageCleanupService
from app.tasks.dispatcher import dispatch_render_job

router = APIRouter()


def _serialize_export(e: ExportFile, video_title: str | None = None) -> ExportFileResponse:
    available = e.status in ("completed", "completed_with_warnings") and bool(e.file_path)
    return ExportFileResponse(
        id=e.id,
        video_id=e.video_id,
        video_title=video_title,
        highlight_id=e.highlight_id,
        audio_asset_id=e.audio_asset_id,
        variant=e.variant,
        filename=e.filename,
        file_size_bytes=e.file_size_bytes,
        expected_duration_seconds=e.expected_duration_seconds,
        actual_duration_seconds=e.actual_duration_seconds,
        width=e.width,
        height=e.height,
        fps=e.fps,
        aspect_ratio=e.aspect_ratio,
        video_codec=e.video_codec,
        audio_codec=e.audio_codec,
        editing_settings=e.editing_settings,
        license_manifest=e.license_manifest,
        validation_report=e.validation_report,
        validation_passed=e.validation_passed,
        status=e.status,
        error_message=e.error_message,
        stream_url=f"/api/exports/{e.id}/stream" if available else None,
        download_url=f"/api/exports/{e.id}/download" if available else None,
        created_at=e.created_at,
        completed_at=e.completed_at,
    )


@router.post("/videos/{video_id}/generate", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
def generate_exports(
    payload: GenerateExportsRequest,
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    variants = [v for v in dict.fromkeys(payload.variants) if v in ("5m", "10m")]
    if not variants:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Specify at least one valid variant ('5m' or '10m').",
        )

    existing_variants = {
        h.variant for h in db.query(Highlight.variant).filter(Highlight.video_id == video.id).all()
    }
    missing = [v for v in variants if v not in existing_variants]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing highlight timeline(s): {', '.join(missing)}. Run analysis first.",
        )

    # Prevent duplicate concurrent render jobs
    active = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.video_id == video.id,
            ProcessingJob.job_type == "render",
            ProcessingJob.status.in_(["queued", "processing"]),
        )
        .first()
    )
    if active:
        return ProcessingJobResponse.model_validate(active)

    job = ProcessingJob(
        video_id=video.id,
        job_type="render",
        status="queued",
        current_stage="Queued",
        progress_percent=0.0,
        stage_message=f"Queued rendering for {', '.join(variants)}...",
        payload={"variants": variants},
    )
    db.add(job)
    video.status = "rendering"
    db.commit()
    db.refresh(job)

    task_id = dispatch_render_job(job.id, video.id, variants, payload.editing_settings.model_dump())
    job.celery_task_id = task_id
    db.commit()
    db.refresh(job)
    return ProcessingJobResponse.model_validate(job)


@router.get("/exports", response_model=list[ExportFileResponse])
def list_exports(
    video_id: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = (
        db.query(ExportFile, Video.title)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(Video.user_id == user.id)
    )
    if video_id:
        q = q.filter(ExportFile.video_id == video_id)
    rows = q.order_by(ExportFile.created_at.desc()).limit(100).all()
    return [_serialize_export(e, title) for e, title in rows]


@router.get("/exports/{export_id}", response_model=ExportFileResponse)
def get_export(
    export_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = (
        db.query(ExportFile, Video.title)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(ExportFile.id == export_id, Video.user_id == user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found.")
    return _serialize_export(row[0], row[1])


@router.get("/exports/{export_id}/stream")
def stream_export(
    export_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    exp = (
        db.query(ExportFile)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(ExportFile.id == export_id, Video.user_id == user.id)
        .first()
    )
    if not exp or not exp.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export file not available.")
    return _stream_file_with_range(request, Path(exp.file_path), media_type="video/mp4")


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    exp = (
        db.query(ExportFile)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(ExportFile.id == export_id, Video.user_id == user.id)
        .first()
    )
    if not exp or not exp.file_path or not Path(exp.file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export file not found on disk.")

    bg_task = None
    if get_settings().auto_delete_export_after_download:
        def _cleanup_after_send(_exp_id: str = exp.id) -> None:
            cdb = SessionLocal()
            try:
                row = cdb.query(ExportFile).filter(ExportFile.id == _exp_id).first()
                if row:
                    StorageCleanupService().delete_export_and_data(cdb, row)
            finally:
                cdb.close()

        bg_task = BackgroundTask(_cleanup_after_send)

    return FileResponse(
        path=exp.file_path,
        media_type="video/mp4",
        filename=exp.filename,
        background=bg_task,
    )


@router.delete("/exports/{export_id}")
def delete_export(
    export_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Manually delete an export MP4 and all remaining source/temp data immediately."""
    exp = (
        db.query(ExportFile)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(ExportFile.id == export_id, Video.user_id == user.id)
        .first()
    )
    if not exp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found.")
    result = StorageCleanupService().delete_export_and_data(db, exp)
    return {"status": "deleted", **result}


@router.get("/exports/{export_id}/license-manifest")
def get_license_manifest(
    export_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    exp = (
        db.query(ExportFile)
        .join(Video, ExportFile.video_id == Video.id)
        .filter(ExportFile.id == export_id, Video.user_id == user.id)
        .first()
    )
    if not exp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found.")
    return JSONResponse(content=exp.license_manifest or {})
