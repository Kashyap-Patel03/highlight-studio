"""ExportFile model."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class ExportFile(Base):
    __tablename__ = "export_files"
    __table_args__ = (
        Index("ix_exports_video_variant", "video_id", "variant"),
        Index("ix_exports_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    highlight_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("highlights.id", ondelete="SET NULL"), nullable=True
    )
    audio_asset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("audio_assets.id", ondelete="SET NULL"), nullable=True
    )

    variant: Mapped[str] = mapped_column(String(24), nullable=False)  # "5m" | "10m"
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    expected_duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    actual_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="original", nullable=False)
    video_codec: Mapped[str] = mapped_column(String(32), default="h264", nullable=False)
    audio_codec: Mapped[str] = mapped_column(String(32), default="aac", nullable=False)

    editing_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    license_manifest: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation_passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    video = relationship("Video", back_populates="exports")
    highlight = relationship("Highlight", back_populates="exports")
    audio_asset = relationship("AudioAsset", back_populates="exports")
