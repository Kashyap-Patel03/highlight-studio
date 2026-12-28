"""Highlight and HighlightClip models."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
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


class Highlight(Base):
    __tablename__ = "highlights"
    __table_args__ = (
        UniqueConstraint("video_id", "variant", name="uq_highlights_video_variant"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    variant: Mapped[str] = mapped_column(String(24), nullable=False)  # "5m" | "10m"
    target_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ready", nullable=False)
    shortfall_warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    video = relationship("Video", back_populates="highlights")
    clips = relationship(
        "HighlightClip",
        back_populates="highlight",
        cascade="all, delete-orphan",
        order_by="HighlightClip.clip_order",
    )
    exports = relationship("ExportFile", back_populates="highlight")


class HighlightClip(Base):
    __tablename__ = "highlight_clips"
    __table_args__ = (
        Index("ix_clips_highlight_order", "highlight_id", "clip_order"),
        CheckConstraint("end_time > start_time", name="ck_clips_time_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    highlight_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("highlights.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scene_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    clip_order: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    duration: Mapped[float] = mapped_column(Float, nullable=False)
    score_snapshot: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="body", nullable=False)  # opening|core|support|ending
    selection_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_user_modified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    transition_type: Mapped[str] = mapped_column(String(32), default="fade", nullable=False)
    caption_override: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    highlight = relationship("Highlight", back_populates="clips")
    scene = relationship("Scene", back_populates="clips")
