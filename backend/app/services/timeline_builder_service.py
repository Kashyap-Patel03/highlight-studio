"""TimelineBuilderService: validates and applies user manual edits to a highlight timeline."""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.highlight import Highlight, HighlightClip
from app.models.scene import Scene
from app.models.video import Video
from app.schemas.highlight import HighlightUpdateRequest


class TimelineBuilderService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def apply_manual_edits(
        self,
        db: Session,
        video: Video,
        variant: str,
        payload: HighlightUpdateRequest,
    ) -> Highlight:
        hl = (
            db.query(Highlight)
            .filter(Highlight.video_id == video.id, Highlight.variant == variant)
            .first()
        )
        if not hl:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Highlight variant '{variant}' not found for this video.",
            )

        if not payload.clips:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Timeline must contain at least one clip.",
            )

        max_duration = video.duration_seconds or float("inf")
        scenes_by_id = {
            s.id: s for s in db.query(Scene).filter(Scene.video_id == video.id).all()
        }

        validated_rows: list[HighlightClip] = []
        total_duration = 0.0
        for idx, item in enumerate(payload.clips):
            if item.end_time <= item.start_time:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Clip #{idx + 1}: end_time ({item.end_time}) must be greater than start_time ({item.start_time}).",
                )
            if item.end_time > max_duration + 0.25:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Clip #{idx + 1}: end_time ({item.end_time:.1f}s) exceeds video duration ({max_duration:.1f}s).",
                )
            if item.scene_id and item.scene_id not in scenes_by_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Clip #{idx + 1}: referenced scene does not belong to this video.",
                )

            clamped_end = min(item.end_time, max_duration)
            dur = round(clamped_end - item.start_time, 3)
            if dur < 0.5:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Clip #{idx + 1}: duration must be at least 0.5 seconds.",
                )

            scene = scenes_by_id.get(item.scene_id) if item.scene_id else None
            score = scene.analysis.importance_score if (scene and scene.analysis) else 50.0
            total_duration += dur
            validated_rows.append(
                HighlightClip(
                    highlight_id=hl.id,
                    scene_id=item.scene_id,
                    clip_order=idx,
                    start_time=round(item.start_time, 3),
                    end_time=round(clamped_end, 3),
                    duration=dur,
                    score_snapshot=round(score, 2),
                    role=item.role or "core",
                    selection_reason=item.selection_reason or "Manually adjusted by editor",
                    is_user_modified=True,
                    transition_type=item.transition_type or ("fade" if idx > 0 else "none"),
                    caption_override=item.caption_override,
                )
            )

        total_duration = round(total_duration, 3)
        delta = round(total_duration - hl.target_duration_seconds, 3)
        if payload.strict_duration and abs(delta) > self.settings.duration_tolerance_seconds:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Timeline duration is {total_duration:.1f}s, which differs from target "
                    f"{hl.target_duration_seconds}s by {delta:+.1f}s (allowed tolerance: "
                    f"±{self.settings.duration_tolerance_seconds:.1f}s)."
                ),
            )

        db.query(HighlightClip).filter(HighlightClip.highlight_id == hl.id).delete()
        for row in validated_rows:
            db.add(row)

        hl.actual_duration_seconds = total_duration
        if abs(delta) <= self.settings.duration_tolerance_seconds:
            hl.status = "ready"
            hl.shortfall_warning = None
        else:
            hl.status = "duration_mismatch"
            direction = "shorter" if delta < 0 else "longer"
            hl.shortfall_warning = (
                f"Manual edits changed duration to {total_duration:.1f}s "
                f"({abs(delta):.1f}s {direction} than the {hl.target_duration_seconds}s target)."
            )

        metrics = dict(hl.summary_metrics or {})
        metrics["clip_count"] = len(validated_rows)
        metrics["user_modified"] = True
        metrics["duration_delta_seconds"] = delta
        hl.summary_metrics = metrics

        db.commit()
        db.refresh(hl)
        return hl
