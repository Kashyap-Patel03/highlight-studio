"""Export and AudioAsset schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class EditingSettings(BaseModel):
    color_grading: bool = True
    color_preset: str = Field(default="natural")  # natural | cinematic | crisp | warm
    brightness: float = Field(default=0.03, ge=-0.3, le=0.3)
    contrast: float = Field(default=1.06, ge=0.7, le=1.5)
    saturation: float = Field(default=1.08, ge=0.5, le=1.6)
    smooth_transitions: bool = True
    transition_duration: float = Field(default=0.45, ge=0.0, le=1.5)
    intro_card: bool = True
    intro_title: Optional[str] = None
    outro_card: bool = True
    outro_text: Optional[str] = None
    animated_captions: bool = True
    highlight_keywords: bool = True
    burn_subtitles: bool = False
    background_music: bool = False
    audio_asset_id: Optional[str] = None
    music_volume: float = Field(default=0.14, ge=0.0, le=0.6)
    sound_effects: bool = False
    sfx_asset_id: Optional[str] = None
    dialogue_enhancement: bool = True
    audio_normalization: bool = True
    aspect_ratio: str = Field(default="1:1-fit")  # original | 16:9 | 9:16 | 9:16-fit | 1:1 | 1:1-fit (4:4)
    resolution_height: int = Field(default=1080, ge=360, le=2160)
    crf: int = Field(default=20, ge=15, le=32)
    max_file_size_mb: Optional[float] = Field(default=180.0, ge=5.0, le=4096.0)
    hindi_banner_enabled: bool = True
    hindi_banner_line1: Optional[str] = Field(default=None, max_length=72)
    hindi_banner_line2: Optional[str] = Field(default=None, max_length=72)
    hindi_banner_bg_color: str = Field(default="#B19CD9")
    hindi_bottom_dialogue_enabled: bool = True
    hindi_bottom_dialogue_text: Optional[str] = Field(default=None, max_length=76)
    hindi_bottom_dialogue_bg_color: str = Field(default="#F7E017")


class GenerateExportsRequest(BaseModel):
    variants: list[str] = Field(default_factory=lambda: ["10m"])
    editing_settings: EditingSettings = Field(default_factory=EditingSettings)


class ExportFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    video_id: str
    video_title: Optional[str] = None
    highlight_id: Optional[str] = None
    audio_asset_id: Optional[str] = None
    variant: str
    filename: str
    file_size_bytes: int
    expected_duration_seconds: float
    actual_duration_seconds: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    aspect_ratio: str
    video_codec: str
    audio_codec: str
    editing_settings: Optional[dict[str, Any]] = None
    license_manifest: Optional[dict[str, Any]] = None
    validation_report: Optional[dict[str, Any]] = None
    validation_passed: bool
    status: str
    error_message: Optional[str] = None
    stream_url: Optional[str] = None
    download_url: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class AudioAssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    asset_type: str
    mood: str
    artist_creator: str
    duration_seconds: float
    license_type: str
    license_source: str
    license_url: Optional[str] = None
    attribution_text: Optional[str] = None
    commercial_use_allowed: bool
    allowed_platforms: Optional[list[str]] = None
    is_builtin: bool
    created_at: datetime
