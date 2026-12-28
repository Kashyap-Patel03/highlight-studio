"""Scene and SceneAnalysis models."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (
        UniqueConstraint("video_id", "scene_index", name="uq_scenes_video_index"),
        Index("ix_scenes_video_time", "video_id", "start_time"),
        CheckConstraint("end_time >= start_time", name="ck_scenes_time_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    duration: Mapped[float] = mapped_column(Float, nullable=False)

    thumbnail_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    keyframe_paths: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # Low-level CV & audio metrics
    avg_brightness: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_contrast: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_saturation: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_motion: Mapped[float | None] = mapped_column(Float, nullable=True)
    blur_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_count_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    audio_energy_db: Mapped[float | None] = mapped_column(Float, nullable=True)
    silence_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    onset_density: Mapped[float | None] = mapped_column(Float, nullable=True)
    color_histogram: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    video = relationship("Video", back_populates="scenes")
    analysis = relationship(
        "SceneAnalysis", back_populates="scene", uselist=False, cascade="all, delete-orphan"
    )
    clips = relationship("HighlightClip", back_populates="scene")


class SceneAnalysis(Base):
    __tablename__ = "scene_analysis"
    __table_args__ = (
        CheckConstraint("importance_score >= 0 AND importance_score <= 100", name="ck_importance_range"),
        CheckConstraint("repetition_risk >= 0 AND repetition_risk <= 100", name="ck_repetition_range"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    scene_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scenes.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )

    main_subject: Mapped[str] = mapped_column(String(255), default="General scene", nullable=False)
    important_action: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    scene_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    speech_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category_tag: Mapped[str] = mapped_column(String(80), default="general", nullable=False)

    # Component scores (0–100)
    content_importance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    visual_interest_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    speech_importance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    engagement_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    story_relevance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    audio_quality_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Weighted composite & separate repetition risk
    importance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    repetition_risk: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    selection_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    keywords: Mapped[list | None] = mapped_column(JSON, nullable=True)
    provider_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    scene = relationship("Scene", back_populates="analysis")
