"""Video upload, management, streaming, scene gallery, transcript, and analysis trigger endpoints."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_video
from app.core.config import get_settings
from app.core.database import get_db
from app.models.export import ExportFile
from app.models.highlight import Highlight
from app.models.job import ProcessingJob
from app.models.scene import Scene
from app.models.transcript import Transcript
from app.models.user import User
from app.models.video import Video
from app.schemas.job import ProcessingJobResponse
from app.schemas.scene import SceneAnalysisResponse, SceneResponse, TranscriptSegmentResponse
from app.schemas.video import (
    QuickClipRequest,
    QuickClipResponse,
    VideoDetailResponse,
    VideoListResponse,
    VideoSummaryResponse,
    VideoUrlImportRequest,
)
from app.services.transcription_service import TranscriptionService
from app.services.video_upload_service import VideoUploadService
from app.services.video_url_import_service import VideoUrlImportService
from app.tasks.dispatcher import dispatch_analysis_job, dispatch_quick_clip_job

router = APIRouter()


def _stream_file_with_range(request: Request, file_path: Path, media_type: str = "video/mp4"):
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found on disk.")

    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")
    chunk_size = 1024 * 1024  # 1 MB

    if range_header and range_header.startswith("bytes="):
        parts = range_header.replace("bytes=", "").split("-")
        start = int(parts[0]) if parts[0] else 0
        end = int(parts[1]) if len(parts) > 1 and parts[1] else file_size - 1
        end = min(end, file_size - 1)
        if start >= file_size or start > end:
            raise HTTPException(status_code=416, detail="Requested range not satisfiable.")
        length = end - start + 1

        def iter_range():
            with file_path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    data = fh.read(min(chunk_size, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        return StreamingResponse(
            iter_range(),
            status_code=206,
            media_type=media_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(length),
            },
        )

    def iter_full():
        with file_path.open("rb") as fh:
            while True:
                data = fh.read(chunk_size)
                if not data:
                    break
                yield data

    return StreamingResponse(
        iter_full(),
        media_type=media_type,
        headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)},
    )


def _to_summary(db: Session, v: Video) -> VideoSummaryResponse:
    scene_count = db.query(func.count(Scene.id)).filter(Scene.video_id == v.id).scalar() or 0
    return VideoSummaryResponse(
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
        scene_count=int(scene_count),
        created_at=v.created_at,
        updated_at=v.updated_at,
    )


@router.post("/upload", response_model=VideoDetailResponse, status_code=status.HTTP_201_CREATED)
async def upload_video(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    category: str = Form("general"),
    rights_confirmed: bool = Form(False),
    rights_note: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    service = VideoUploadService()
    video = await service.save_upload(
        db=db,
        upload=file,
        user_id=user.id,
        title=title,
        category=category,
        rights_confirmed=rights_confirmed,
        rights_note=rights_note,
    )
    return _build_detail(db, video)


@router.post("/import-url", response_model=VideoDetailResponse, status_code=status.HTTP_201_CREATED)
def import_video_from_url(
    payload: VideoUrlImportRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Import an authorized YouTube link or direct HTTPS video URL and optionally start analysis."""
    service = VideoUrlImportService()
    video = service.import_from_url(
        db=db,
        url=payload.url,
        user_id=user.id,
        title=payload.title,
        category=payload.category,
        rights_confirmed=payload.rights_confirmed,
        rights_note=payload.rights_note,
    )
    if payload.auto_analyze:
        job = ProcessingJob(
            video_id=video.id,
            job_type="analyze",
            status="queued",
            current_stage="Queued",
            progress_percent=0.0,
            stage_message="Analysis job queued automatically after link import...",
        )
        db.add(job)
        video.status = "queued"
        db.commit()
        db.refresh(job)
        task_id = dispatch_analysis_job(job.id, video.id)
        job.celery_task_id = task_id
        db.commit()
        db.refresh(video)
    return _build_detail(db, video)


@router.post("/quick-clip", response_model=QuickClipResponse, status_code=status.HTTP_202_ACCEPTED)
def quick_best_clip(
    payload: QuickClipRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """One-step workflow: import authorized URL -> analyze -> select best continuous clip -> direct MP4 download."""
    clip_sec = max(30, min(600, int(payload.clip_duration_seconds)))
    raw_aspect = (payload.aspect_ratio or "1:1-fit").strip()
    if raw_aspect == "4:4":
        raw_aspect = "1:1-fit"
    aspect = raw_aspect if raw_aspect in ("original", "16:9", "9:16", "9:16-fit", "1:1", "1:1-fit") else "1:1-fit"

    video = VideoUrlImportService().import_from_url(
        db=db,
        url=payload.url,
        user_id=user.id,
        title=payload.title,
        category=payload.category,
        rights_confirmed=payload.rights_confirmed,
        rights_note=payload.rights_note,
    )

    job = ProcessingJob(
        video_id=video.id,
        job_type="quick_clip",
        status="queued",
        current_stage="Queued",
        progress_percent=2.0,
        stage_message=f"Queued AI analysis & best {clip_sec // 60}-minute continuous clip rendering...",
        payload={"clip_duration_seconds": clip_sec, "aspect_ratio": aspect},
    )
    db.add(job)
    video.status = "queued"
    db.commit()
    db.refresh(job)

    task_id = dispatch_quick_clip_job(
        job.id,
        video.id,
        clip_sec,
        aspect,
        burn_captions=payload.burn_captions,
        max_file_size_mb=payload.max_file_size_mb,
        hindi_banner_enabled=payload.hindi_banner_enabled,
        hindi_banner_line1=payload.hindi_banner_line1,
        hindi_banner_line2=payload.hindi_banner_line2,
        hindi_banner_bg_color=payload.hindi_banner_bg_color,
        skip_start_seconds=max(0.0, float(payload.skip_start_seconds)),
        skip_end_seconds=max(0.0, float(payload.skip_end_seconds)),
        hindi_bottom_dialogue_enabled=payload.hindi_bottom_dialogue_enabled,
        hindi_bottom_dialogue_text=payload.hindi_bottom_dialogue_text,
        hindi_bottom_dialogue_bg_color=payload.hindi_bottom_dialogue_bg_color,
    )
    job.celery_task_id = task_id
    db.commit()
    db.refresh(job)

    return QuickClipResponse(
        video_id=video.id,
        job_id=job.id,
        title=video.title,
        clip_duration_seconds=clip_sec,
        status=job.status,
        job_status_url=f"/api/jobs/{job.id}",
    )


@router.get("", response_model=VideoListResponse)
def list_videos(
    skip: int = 0,
    limit: int = 50,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(Video).filter(Video.user_id == user.id)
    if status_filter:
        q = q.filter(Video.status == status_filter)
    total = q.count()
    items = q.order_by(Video.created_at.desc()).offset(skip).limit(min(limit, 100)).all()
    return VideoListResponse(items=[_to_summary(db, v) for v in items], total=total)


@router.get("/{video_id}", response_model=VideoDetailResponse)
def get_video(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    return _build_detail(db, video)


@router.delete("/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_video(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    for p_str in (video.stored_path, video.poster_path, video.audio_path):
        if p_str:
            p = Path(p_str)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
    for d in (
        settings.thumbnails_dir / video.id,
        settings.exports_dir / video.id,
    ):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    db.delete(video)
    db.commit()
    return None


@router.get("/{video_id}/poster")
def get_video_poster(video: Video = Depends(get_owned_video)):
    if not video.poster_path or not Path(video.poster_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Poster not available.")
    return FileResponse(video.poster_path, media_type="image/jpeg")


@router.get("/{video_id}/stream")
def stream_video(request: Request, video: Video = Depends(get_owned_video)):
    return _stream_file_with_range(request, Path(video.stored_path), media_type=video.mime_type or "video/mp4")


@router.post("/{video_id}/analyze", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_analysis(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    # Prevent duplicate active analysis jobs
    active = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.video_id == video.id,
            ProcessingJob.job_type == "analyze",
            ProcessingJob.status.in_(["queued", "processing"]),
        )
        .first()
    )
    if active:
        return ProcessingJobResponse.model_validate(active)

    job = ProcessingJob(
        video_id=video.id,
        job_type="analyze",
        status="queued",
        current_stage="Queued",
        progress_percent=0.0,
        stage_message="Analysis job queued...",
    )
    db.add(job)
    video.status = "queued"
    db.commit()
    db.refresh(job)

    task_id = dispatch_analysis_job(job.id, video.id)
    job.celery_task_id = task_id
    db.commit()
    db.refresh(job)
    return ProcessingJobResponse.model_validate(job)


@router.get("/{video_id}/jobs", response_model=list[ProcessingJobResponse])
def list_video_jobs(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == video.id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(20)
        .all()
    )
    return [ProcessingJobResponse.model_validate(r) for r in rows]


@router.get("/{video_id}/scenes", response_model=list[SceneResponse])
def list_video_scenes(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    scenes = (
        db.query(Scene)
        .filter(Scene.video_id == video.id)
        .order_by(Scene.scene_index)
        .all()
    )
    transcripts = (
        db.query(Transcript)
        .filter(Transcript.video_id == video.id)
        .order_by(Transcript.start_time)
        .all()
    )
    out: list[SceneResponse] = []
    for s in scenes:
        analysis_resp = SceneAnalysisResponse.model_validate(s.analysis) if s.analysis else None
        excerpt = TranscriptionService.get_text_for_range(transcripts, s.start_time, s.end_time)
        out.append(
            SceneResponse(
                id=s.id,
                video_id=s.video_id,
                scene_index=s.scene_index,
                start_time=s.start_time,
                end_time=s.end_time,
                duration=s.duration,
                thumbnail_url=f"/api/videos/{video.id}/scenes/{s.id}/thumbnail" if s.thumbnail_path else None,
                avg_brightness=s.avg_brightness,
                avg_contrast=s.avg_contrast,
                avg_saturation=s.avg_saturation,
                avg_motion=s.avg_motion,
                blur_score=s.blur_score,
                face_count_avg=s.face_count_avg,
                audio_energy_db=s.audio_energy_db,
                silence_ratio=s.silence_ratio,
                onset_density=s.onset_density,
                analysis=analysis_resp,
                transcript_excerpt=excerpt[:400],
            )
        )
    return out


@router.get("/{video_id}/scenes/{scene_id}/thumbnail")
def get_scene_thumbnail(
    scene_id: str,
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    scene = db.query(Scene).filter(Scene.id == scene_id, Scene.video_id == video.id).first()
    if not scene or not scene.thumbnail_path or not Path(scene.thumbnail_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found.")
    return FileResponse(scene.thumbnail_path, media_type="image/jpeg")


@router.get("/{video_id}/transcripts", response_model=list[TranscriptSegmentResponse])
def list_video_transcripts(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Transcript)
        .filter(Transcript.video_id == video.id)
        .order_by(Transcript.segment_index)
        .all()
    )
    return [TranscriptSegmentResponse.model_validate(r) for r in rows]


def _build_detail(db: Session, v: Video) -> VideoDetailResponse:
    summary = _to_summary(db, v)
    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == v.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    variants = [
        h.variant for h in db.query(Highlight.variant).filter(Highlight.video_id == v.id).all()
    ]
    export_count = db.query(func.count(ExportFile.id)).filter(ExportFile.video_id == v.id).scalar() or 0
    return VideoDetailResponse(
        **summary.model_dump(),
        file_hash_sha256=v.file_hash_sha256,
        bitrate_kbps=v.bitrate_kbps,
        rights_note=v.rights_note,
        rights_confirmed_at=v.rights_confirmed_at,
        latest_job=ProcessingJobResponse.model_validate(latest_job) if latest_job else None,
        highlight_variants=sorted(variants),
        export_count=int(export_count),
    )
