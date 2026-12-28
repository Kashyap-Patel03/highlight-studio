"""VideoUploadService: safe streaming upload, hashing, validation, and storage."""
from __future__ import annotations

import hashlib
import logging
import mimetypes
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import ensure_within_directory, sanitize_filename
from app.models.video import Video
from app.services.video_metadata_service import VideoMetadataError, VideoMetadataService

logger = logging.getLogger(__name__)

CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB streaming chunks (safe for 4 GB RAM & large videos)

ALLOWED_CATEGORIES = {
    "general",
    "business",
    "manufacturing",
    "factory_tour",
    "events",
    "travel",
    "educational",
    "interviews",
    "personal",
    "promotional",
    "entertainment",
}


class VideoUploadService:
    def __init__(self, metadata_service: Optional[VideoMetadataService] = None):
        self.settings = get_settings()
        self.metadata_service = metadata_service or VideoMetadataService()

    async def save_upload(
        self,
        db: Session,
        upload: UploadFile,
        user_id: str,
        title: Optional[str] = None,
        category: str = "general",
        rights_confirmed: bool = False,
        rights_note: Optional[str] = None,
    ) -> Video:
        if not rights_confirmed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "You must confirm that you own or have permission to edit and publish "
                    "the uploaded video before uploading."
                ),
            )

        raw_name = upload.filename or "uploaded_video.mp4"
        ext = Path(raw_name).suffix.lower()
        if ext not in self.settings.allowed_extensions_set:
            allowed = ", ".join(sorted(self.settings.allowed_extensions_set))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported video format '{ext}'. Allowed formats: {allowed}.",
            )

        clean_category = (category or "general").strip().lower()
        if clean_category not in ALLOWED_CATEGORIES:
            clean_category = "general"

        video_id = str(uuid.uuid4())
        safe_name = sanitize_filename(raw_name)
        stored_filename = f"{video_id}_{safe_name}"
        dest_path = ensure_within_directory(
            self.settings.uploads_dir / stored_filename, self.settings.uploads_dir
        )

        total_bytes = 0
        sha256 = hashlib.sha256()

        try:
            with dest_path.open("wb") as out:
                while True:
                    chunk = await upload.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > self.settings.max_upload_size_bytes:
                        raise HTTPException(
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail=f"File exceeds maximum allowed size of {self.settings.max_upload_size_mb} MB.",
                        )
                    sha256.update(chunk)
                    out.write(chunk)
        except HTTPException:
            self._safe_unlink(dest_path)
            raise
        except Exception as exc:
            self._safe_unlink(dest_path)
            logger.exception("Failed saving uploaded video")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to store uploaded file: {exc}",
            ) from exc

        if total_bytes == 0:
            self._safe_unlink(dest_path)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )

        # Validate integrity & extract technical metadata
        try:
            meta = self.metadata_service.extract_metadata(dest_path)
        except VideoMetadataError as exc:
            self._safe_unlink(dest_path)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or corrupted video file: {exc}",
            ) from exc

        # Enforce configurable duration limit
        if meta.duration_seconds > self.settings.max_video_duration_seconds:
            self._safe_unlink(dest_path)
            max_min = self.settings.max_video_duration_minutes
            actual_min = round(meta.duration_seconds / 60.0, 1)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Video duration ({actual_min} min) exceeds the configured limit "
                    f"of {max_min} minutes."
                ),
            )

        poster_seek = min(1.5, max(0.0, meta.duration_seconds * 0.1))
        poster_path = self.metadata_service.generate_poster(dest_path, video_id, poster_seek)

        mime_type = upload.content_type or mimetypes.guess_type(raw_name)[0] or "video/mp4"
        video_title = (title or Path(raw_name).stem.replace("_", " ").replace("-", " ").strip())[:255]
        if not video_title:
            video_title = f"Video {video_id[:8]}"

        video = Video(
            id=video_id,
            user_id=user_id,
            title=video_title,
            original_filename=raw_name[:255],
            stored_path=str(dest_path),
            mime_type=mime_type,
            file_hash_sha256=sha256.hexdigest(),
            file_size_bytes=total_bytes,
            duration_seconds=meta.duration_seconds,
            width=meta.width,
            height=meta.height,
            fps=meta.fps,
            video_codec=meta.video_codec,
            audio_codec=meta.audio_codec,
            bitrate_kbps=meta.bitrate_kbps,
            has_audio=meta.has_audio,
            poster_path=str(poster_path) if poster_path else None,
            category=clean_category,
            status="uploaded",
            rights_confirmed=True,
            rights_note=(rights_note or "User confirmed ownership or editing permission.")[:500],
            rights_confirmed_at=datetime.now(timezone.utc),
        )
        db.add(video)
        db.commit()
        db.refresh(video)
        logger.info(
            "Uploaded video %s (%s, %.1fs, %dx%d, %.2f MB)",
            video.id,
            video.original_filename,
            video.duration_seconds or 0.0,
            video.width or 0,
            video.height or 0,
            video.file_size_bytes / (1024 * 1024),
        )
        return video

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
