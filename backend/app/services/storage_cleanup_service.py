"""StorageCleanupService: deletes source videos, audio, frames, and temp artifacts after render."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.export import ExportFile
from app.models.video import Video

logger = logging.getLogger(__name__)


class StorageCleanupService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def cleanup_source_artifacts(self, db: Session, video: Video) -> dict[str, int]:
        """Delete source upload, extracted WAV, thumbnails/keyframes, and transcript snapshot after export."""
        freed_bytes = 0
        deleted_items = 0

        for path_str in (video.stored_path, video.audio_path, video.poster_path):
            if not path_str:
                continue
            freed, count = self._delete_file(Path(path_str))
            freed_bytes += freed
            deleted_items += count

        # Delete extracted scene thumbnails & keyframes directory
        thumb_dir = self.settings.thumbnails_dir / video.id
        if thumb_dir.exists():
            freed_bytes += self._dir_size(thumb_dir)
            shutil.rmtree(thumb_dir, ignore_errors=True)
            deleted_items += 1

        # Delete transcript JSON snapshot
        tr_json = self.settings.transcripts_dir / f"{video.id}.json"
        freed, count = self._delete_file(tr_json)
        freed_bytes += freed
        deleted_items += count

        video.audio_path = None
        video.poster_path = None
        db.commit()

        logger.info(
            "Cleaned up %d source artifact(s) for video %s (freed %.2f MB)",
            deleted_items,
            video.id,
            freed_bytes / (1024 * 1024),
        )
        return {"deleted_items": deleted_items, "freed_bytes": freed_bytes}

    def delete_export_and_data(self, db: Session, export_row: ExportFile) -> dict[str, int]:
        """Delete rendered MP4 export file and clean up its parent source artifacts."""
        freed_bytes = 0
        deleted_items = 0

        if export_row.file_path:
            freed, count = self._delete_file(Path(export_row.file_path))
            freed_bytes += freed
            deleted_items += count

        video_id = export_row.video_id
        db.delete(export_row)
        db.commit()

        # If no remaining completed exports belong to this video, clean up video dir & record
        remaining = db.query(ExportFile).filter(ExportFile.video_id == video_id).count()
        if remaining == 0:
            video = db.query(Video).filter(Video.id == video_id).first()
            if video:
                res = self.cleanup_source_artifacts(db, video)
                freed_bytes += res["freed_bytes"]
                deleted_items += res["deleted_items"]
                export_dir = self.settings.exports_dir / video_id
                if export_dir.exists():
                    freed_bytes += self._dir_size(export_dir)
                    shutil.rmtree(export_dir, ignore_errors=True)
                db.delete(video)
                db.commit()

        logger.info("Deleted export and related data (freed %.2f MB)", freed_bytes / (1024 * 1024))
        return {"deleted_items": deleted_items, "freed_bytes": freed_bytes}

    @staticmethod
    def _delete_file(path: Path) -> tuple[int, int]:
        try:
            if path.exists() and path.is_file():
                size = path.stat().st_size
                path.unlink()
                return size, 1
        except OSError as exc:
            logger.warning("Could not delete %s: %s", path, exc)
        return 0, 0

    @staticmethod
    def _dir_size(directory: Path) -> int:
        total = 0
        for item in directory.rglob("*"):
            try:
                if item.is_file():
                    total += item.stat().st_size
            except OSError:
                pass
        return total
