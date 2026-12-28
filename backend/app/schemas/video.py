"""Video and Dashboard schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from app.schemas.job import ProcessingJobResponse


class VideoSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    duration_seconds: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    video_codec: Optional[str] = None
    audio_codec: Optional[str] = None
    has_audio: bool = False
    category: str
    status: str
    error_message: Optional[str] = None
    rights_confirmed: bool
    poster_url: Optional[str] = None
    stream_url: Optional[str] = None
    scene_count: int = 0
    created_at: datetime
    updated_at: datetime


class VideoDetailResponse(VideoSummaryResponse):
    file_hash_sha256: Optional[str] = None
    bitrate_kbps: Optional[int] = None
    rights_note: Optional[str] = None
    rights_confirmed_at: Optional[datetime] = None
    latest_job: Optional[ProcessingJobResponse] = None
    highlight_variants: list[str] = []
    export_count: int = 0


class VideoListResponse(BaseModel):
    items: list[VideoSummaryResponse]
    total: int


class DashboardStatsResponse(BaseModel):
    total_uploaded: int
    completed_projects: int
    processing_projects: int
    failed_projects: int
    total_exports: int
    total_scenes_analyzed: int
    recent_videos: list[VideoSummaryResponse]


class VideoUrlImportRequest(BaseModel):
    url: str
    title: Optional[str] = None
    category: str = "general"
    rights_confirmed: bool = False
    rights_note: Optional[str] = None
    auto_analyze: bool = True


class QuickClipRequest(BaseModel):
    url: str
    clip_duration_seconds: int = 600
    skip_start_seconds: float = 60.0
    skip_end_seconds: float = 60.0
    aspect_ratio: str = "1:1-fit"
    burn_captions: bool = True
    max_file_size_mb: Optional[float] = 180.0
    hindi_banner_enabled: bool = True
    hindi_banner_line1: Optional[str] = None
    hindi_banner_line2: Optional[str] = None
    hindi_banner_bg_color: str = "#B19CD9"
    hindi_bottom_dialogue_enabled: bool = True
    hindi_bottom_dialogue_text: Optional[str] = None
    hindi_bottom_dialogue_bg_color: str = "#F7E017"
    title: Optional[str] = None
    category: str = "general"
    rights_confirmed: bool = False
    rights_note: Optional[str] = None


class QuickClipResponse(BaseModel):
    video_id: str
    job_id: str
    title: str
    clip_duration_seconds: int
    status: str
    job_status_url: str


