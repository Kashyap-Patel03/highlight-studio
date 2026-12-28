"""Scene, SceneAnalysis, and Transcript schemas."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class SceneAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    scene_id: str
    main_subject: str
    important_action: str
    scene_summary: str
    speech_summary: str
    category_tag: str
    content_importance_score: float
    visual_interest_score: float
    speech_importance_score: float
    engagement_score: float
    story_relevance_score: float
    audio_quality_score: float
    importance_score: float
    repetition_risk: float
    selection_reason: str
    keywords: Optional[list[str]] = None
    provider_meta: Optional[dict[str, Any]] = None


class SceneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    video_id: str
    scene_index: int
    start_time: float
    end_time: float
    duration: float
    thumbnail_url: Optional[str] = None
    avg_brightness: Optional[float] = None
    avg_contrast: Optional[float] = None
    avg_saturation: Optional[float] = None
    avg_motion: Optional[float] = None
    blur_score: Optional[float] = None
    face_count_avg: Optional[float] = None
    audio_energy_db: Optional[float] = None
    silence_ratio: Optional[float] = None
    onset_density: Optional[float] = None
    analysis: Optional[SceneAnalysisResponse] = None
    transcript_excerpt: str = ""


class TranscriptSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    segment_index: int
    start_time: float
    end_time: float
    text: str
    language: str
    confidence: Optional[float] = None
    speaker_label: Optional[str] = None
    words: Optional[list[dict[str, Any]]] = None
