"""Highlight and Timeline editing schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class HighlightClipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    highlight_id: str
    scene_id: Optional[str] = None
    clip_order: int
    start_time: float
    end_time: float
    duration: float
    score_snapshot: float
    role: str
    selection_reason: str
    is_user_modified: bool
    transition_type: str
    caption_override: Optional[str] = None
    thumbnail_url: Optional[str] = None
    main_subject: Optional[str] = None
    scene_summary: Optional[str] = None


class HighlightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    video_id: str
    variant: str
    target_duration_seconds: int
    actual_duration_seconds: float
    duration_delta_seconds: float = 0.0
    is_exact_duration: bool = False
    status: str
    shortfall_warning: Optional[str] = None
    summary_metrics: Optional[dict[str, Any]] = None
    clips: list[HighlightClipResponse] = []
    updated_at: datetime


class HighlightClipEditItem(BaseModel):
    scene_id: Optional[str] = None
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., gt=0.0)
    role: str = Field(default="core")
    transition_type: str = Field(default="fade")
    selection_reason: str = Field(default="Manually edited clip")
    caption_override: Optional[str] = None


class HighlightUpdateRequest(BaseModel):
    clips: list[HighlightClipEditItem]
    strict_duration: bool = False


class RegenerateHighlightRequest(BaseModel):
    target_duration_seconds: Optional[int] = Field(default=None, ge=10, le=1800)
    prefer_chronological: bool = True
    max_repetition_risk: float = Field(default=68.0, ge=0.0, le=100.0)
