"""Highlight retrieval, manual timeline editing, and regeneration endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_owned_video
from app.core.config import get_settings
from app.core.database import get_db
from app.models.highlight import Highlight
from app.models.scene import Scene
from app.models.transcript import Transcript
from app.models.video import Video
from app.schemas.highlight import (
    HighlightClipResponse,
    HighlightResponse,
    HighlightUpdateRequest,
    RegenerateHighlightRequest,
)
from app.services.highlight_selection_service import HighlightSelectionService
from app.services.timeline_builder_service import TimelineBuilderService

router = APIRouter()


def _serialize_highlight(db: Session, video: Video, hl: Highlight) -> HighlightResponse:
    settings = get_settings()
    scenes_map = {
        s.id: s for s in db.query(Scene).filter(Scene.video_id == video.id).all()
    }
    clips_out: list[HighlightClipResponse] = []
    for c in sorted(hl.clips, key=lambda x: x.clip_order):
        sc = scenes_map.get(c.scene_id) if c.scene_id else None
        clips_out.append(
            HighlightClipResponse(
                id=c.id,
                highlight_id=c.highlight_id,
                scene_id=c.scene_id,
                clip_order=c.clip_order,
                start_time=c.start_time,
                end_time=c.end_time,
                duration=c.duration,
                score_snapshot=c.score_snapshot,
                role=c.role,
                selection_reason=c.selection_reason,
                is_user_modified=c.is_user_modified,
                transition_type=c.transition_type,
                caption_override=c.caption_override,
                thumbnail_url=(
                    f"/api/videos/{video.id}/scenes/{sc.id}/thumbnail"
                    if (sc and sc.thumbnail_path)
                    else None
                ),
                main_subject=sc.analysis.main_subject if (sc and sc.analysis) else None,
                scene_summary=sc.analysis.scene_summary if (sc and sc.analysis) else None,
            )
        )
    delta = round(hl.actual_duration_seconds - hl.target_duration_seconds, 3)
    return HighlightResponse(
        id=hl.id,
        video_id=hl.video_id,
        variant=hl.variant,
        target_duration_seconds=hl.target_duration_seconds,
        actual_duration_seconds=hl.actual_duration_seconds,
        duration_delta_seconds=delta,
        is_exact_duration=abs(delta) <= settings.duration_tolerance_seconds,
        status=hl.status,
        shortfall_warning=hl.shortfall_warning,
        summary_metrics=hl.summary_metrics,
        clips=clips_out,
        updated_at=hl.updated_at,
    )


@router.get("/videos/{video_id}/highlights", response_model=list[HighlightResponse])
def get_video_highlights(
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Highlight)
        .filter(Highlight.video_id == video.id)
        .order_by(Highlight.target_duration_seconds)
        .all()
    )
    return [_serialize_highlight(db, video, h) for h in rows]


@router.put("/videos/{video_id}/highlights/{variant}", response_model=HighlightResponse)
def update_highlight_timeline(
    variant: str,
    payload: HighlightUpdateRequest,
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    if variant not in ("5m", "10m"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Variant must be '5m' or '10m'.")
    hl = TimelineBuilderService().apply_manual_edits(db, video, variant, payload)
    return _serialize_highlight(db, video, hl)


@router.post("/videos/{video_id}/highlights/{variant}/regenerate", response_model=HighlightResponse)
def regenerate_highlight(
    variant: str,
    payload: RegenerateHighlightRequest,
    video: Video = Depends(get_owned_video),
    db: Session = Depends(get_db),
):
    if variant not in ("5m", "10m"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Variant must be '5m' or '10m'.")
    scenes = db.query(Scene).filter(Scene.video_id == video.id).order_by(Scene.scene_index).all()
    if not scenes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No analyzed scenes found. Run video analysis first.",
        )
    transcripts = (
        db.query(Transcript).filter(Transcript.video_id == video.id).order_by(Transcript.start_time).all()
    )
    hl = HighlightSelectionService().regenerate_variant(
        db=db,
        video_id=video.id,
        variant=variant,
        scenes=scenes,
        transcripts=transcripts,
        video_duration=video.duration_seconds or sum(s.duration for s in scenes),
        target_seconds=payload.target_duration_seconds,
        prefer_chronological=payload.prefer_chronological,
        max_repetition_risk=payload.max_repetition_risk,
    )
    return _serialize_highlight(db, video, hl)
