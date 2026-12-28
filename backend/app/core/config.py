"""Application configuration loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]  # d:\Shorts make


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Highlight Studio"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api"
    log_level: str = "INFO"

    # Security
    secret_key: str = "dev-insecure-change-me-in-production-64-chars-minimum-secret-key"
    access_token_expire_minutes: int = 1440
    auth_required: bool = False
    cors_origins: str = "http://localhost:4200,http://127.0.0.1:4200,http://localhost:80"

    # Database
    database_url: str = f"sqlite:///{(BASE_DIR / 'ai_highlight_studio.db').as_posix()}"

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    task_runner: str = "local"  # "celery" or "local"

    # Storage
    storage_root: str = str(BASE_DIR / "storage")
    max_upload_size_mb: int = 8192
    max_video_duration_minutes: float = 40.0
    allowed_video_extensions: str = ".mp4,.mov,.mkv,.avi"

    # Target Highlight Durations (seconds)
    short_highlight_seconds: int = 300
    extended_highlight_seconds: int = 600
    duration_tolerance_seconds: float = 2.0
    skip_start_seconds: float = 60.0
    skip_end_seconds: float = 60.0
    auto_cleanup_source_after_render: bool = True
    auto_delete_export_after_download: bool = False

    # FFmpeg
    ffmpeg_path: str = ""
    ffprobe_path: str = ""

    # Scene Detection & Sampling
    scene_detector_threshold: float = 27.0
    min_scene_length_seconds: float = 2.5
    max_scene_length_seconds: float = 45.0
    keyframes_per_scene: int = 3
    analysis_segment_seconds: int = 300

    # AI Providers
    stt_provider: str = "local"  # local | openai | disabled
    whisper_model_size: str = "base"
    whisper_device: str = "auto"
    whisper_compute_type: str = "int8"
    whisper_language: str = "hi"  # "hi" source audio language; leave empty for auto-detect
    whisper_task: str = "translate"  # "translate" -> English captions | "transcribe" -> source language

    vlm_provider: str = "local"  # local | openai
    vlm_max_frames_per_scene: int = 3

    llm_provider: str = "local"  # local | openai

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_vlm_model: str = "gpt-4o-mini"
    openai_llm_model: str = "gpt-4o-mini"
    openai_whisper_model: str = "whisper-1"

    # Scoring weights (must sum to 1.0)
    weight_content_importance: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_visual_interest: float = Field(default=0.20, ge=0.0, le=1.0)
    weight_speech_importance: float = Field(default=0.20, ge=0.0, le=1.0)
    weight_engagement: float = Field(default=0.15, ge=0.0, le=1.0)
    weight_story_relevance: float = Field(default=0.10, ge=0.0, le=1.0)
    weight_audio_quality: float = Field(default=0.10, ge=0.0, le=1.0)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {
            (ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}")
            for ext in self.allowed_video_extensions.split(",")
            if ext.strip()
        }

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def max_video_duration_seconds(self) -> float:
        return self.max_video_duration_minutes * 60.0

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_root)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        return p

    @property
    def uploads_dir(self) -> Path:
        return self.storage_path / "uploads"

    @property
    def temp_dir(self) -> Path:
        return self.storage_path / "temp"

    @property
    def thumbnails_dir(self) -> Path:
        return self.storage_path / "thumbnails"

    @property
    def audio_dir(self) -> Path:
        return self.storage_path / "audio"

    @property
    def transcripts_dir(self) -> Path:
        return self.storage_path / "transcripts"

    @property
    def exports_dir(self) -> Path:
        return self.storage_path / "exports"

    @property
    def assets_music_dir(self) -> Path:
        return self.storage_path / "assets" / "music"

    @property
    def assets_sfx_dir(self) -> Path:
        return self.storage_path / "assets" / "sfx"

    def ensure_storage_dirs(self) -> None:
        for d in (
            self.uploads_dir,
            self.temp_dir,
            self.thumbnails_dir,
            self.audio_dir,
            self.transcripts_dir,
            self.exports_dir,
            self.assets_music_dir,
            self.assets_sfx_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_storage_dirs()
    return settings
