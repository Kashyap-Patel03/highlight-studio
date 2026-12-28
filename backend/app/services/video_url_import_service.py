"""VideoUrlImportService: copyright-safe import from YouTube or direct HTTPS video URLs."""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import mimetypes
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import ensure_within_directory, sanitize_filename
from app.models.video import Video
from app.services.ffmpeg_utils import FFmpegError, get_ffmpeg_binary
from app.services.video_metadata_service import VideoMetadataError, VideoMetadataService
from app.services.video_upload_service import ALLOWED_CATEGORIES

logger = logging.getLogger(__name__)

CHUNK_SIZE = 4 * 1024 * 1024
_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}


def is_youtube_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    return host in _YOUTUBE_HOSTS or host.endswith(".youtube.com")


def validate_public_http_url(url: str) -> str:
    """Validate URL scheme and block localhost/private/metadata IPs (SSRF protection)."""
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid http:// or https:// video URL.",
        )

    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Localhost and loopback URLs are not allowed.",
        )

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        # Allow unit tests / offline clarity to fail cleanly on unreachable hosts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not resolve host '{host}'. Check the URL and internet connection.",
        )

    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Private or internal network URLs are not allowed.",
            )

    return clean


class VideoUrlImportService:
    def __init__(self, metadata_service: Optional[VideoMetadataService] = None):
        self.settings = get_settings()
        self.metadata_service = metadata_service or VideoMetadataService()

    def import_from_url(
        self,
        db: Session,
        url: str,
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
                    "You must confirm that you own or have permission to download, edit, "
                    "and publish this video before importing from a URL."
                ),
            )

        clean_url = validate_public_http_url(url)
        clean_category = (category or "general").strip().lower()
        if clean_category not in ALLOWED_CATEGORIES:
            clean_category = "general"

        video_id = str(uuid.uuid4())
        dest_path: Optional[Path] = None
        detected_title: Optional[str] = None
        original_filename: str = f"imported_{video_id[:8]}.mp4"

        try:
            if is_youtube_url(clean_url):
                dest_path, detected_title, original_filename = self._download_youtube(
                    clean_url, video_id
                )
            else:
                dest_path, detected_title, original_filename = self._download_direct_http(
                    clean_url, video_id
                )

            file_size = dest_path.stat().st_size
            if file_size == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Imported video file is empty.",
                )

            if file_size > self.settings.max_upload_size_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Imported video exceeds maximum allowed size of {self.settings.max_upload_size_mb} MB.",
                )

            # Integrity & stream validation
            try:
                meta = self.metadata_service.extract_metadata(dest_path)
            except VideoMetadataError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Imported file is not a valid playable video: {exc}",
                ) from exc

            if meta.duration_seconds > self.settings.max_video_duration_seconds:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Video duration ({meta.duration_seconds / 60.0:.1f} min) exceeds "
                        f"the configured limit of {self.settings.max_video_duration_minutes} minutes."
                    ),
                )

            file_hash = self._compute_sha256(dest_path)
            poster_seek = min(1.5, max(0.0, meta.duration_seconds * 0.1))
            poster_path = self.metadata_service.generate_poster(dest_path, video_id, poster_seek)

            final_title = (title or detected_title or Path(original_filename).stem).strip()[:255]
            if not final_title:
                final_title = f"Imported Video {video_id[:8]}"

            mime_type = mimetypes.guess_type(original_filename)[0] or "video/mp4"
            note = (
                rights_note
                or f"User confirmed rights to import from authorized URL: {clean_url}"
            )[:500]

            video = Video(
                id=video_id,
                user_id=user_id,
                title=final_title,
                original_filename=sanitize_filename(original_filename)[:255],
                stored_path=str(dest_path),
                mime_type=mime_type,
                file_hash_sha256=file_hash,
                file_size_bytes=file_size,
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
                rights_note=note,
                rights_confirmed_at=datetime.now(timezone.utc),
            )
            db.add(video)
            db.commit()
            db.refresh(video)
            logger.info(
                "Imported video %s from URL (%s, %.1fs, %.2f MB)",
                video.id,
                original_filename,
                meta.duration_seconds,
                file_size / (1024 * 1024),
            )
            return video
        except HTTPException:
            if dest_path:
                self._safe_unlink(dest_path)
            raise
        except Exception as exc:
            if dest_path:
                self._safe_unlink(dest_path)
            logger.exception("URL import failed for %s", clean_url)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to import video from URL: {exc}",
            ) from exc

    def _download_youtube(self, url: str, video_id: str) -> tuple[Path, Optional[str], str]:
        try:
            import yt_dlp  # type: ignore
        except ImportError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="yt-dlp is not installed on the server. Install `yt-dlp` to import YouTube links.",
            ) from exc

        ffmpeg_loc: Optional[str] = None
        try:
            ffmpeg_loc = get_ffmpeg_binary()
        except FFmpegError:
            pass

        # Step 1: Fast metadata preflight check (avoids wasting time downloading >40-min or live videos!)
        probe_opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
        }
        try:
            with yt_dlp.YoutubeDL(probe_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            msg = str(exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Could not access YouTube video ({msg[:220]}). "
                    "If the video is private, age-gated, or blocked by YouTube, please download it "
                    "from YouTube Studio and upload the file directly."
                ),
            ) from exc

        if not info:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not retrieve metadata for the provided YouTube URL.",
            )

        if info.get("is_live"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Live streams cannot be imported. Wait until the stream finishes.",
            )

        duration = info.get("duration")
        if duration and float(duration) > self.settings.max_video_duration_seconds:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"YouTube video duration ({float(duration) / 60.0:.1f} min) exceeds "
                    f"the configured limit of {self.settings.max_video_duration_minutes} minutes."
                ),
            )

        yt_title = str(info.get("title") or "").strip() or None
        safe_stem = sanitize_filename(yt_title or f"youtube_{video_id[:8]}")
        out_template = str(
            ensure_within_directory(
                self.settings.uploads_dir / f"{video_id}_{safe_stem}.%(ext)s",
                self.settings.uploads_dir,
            )
        )

        # Prefer <=1080p MP4/H.264 + M4A for fast download & fast FFmpeg highlight rendering
        dl_opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "format": (
                "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo[height<=1080]+bestaudio/"
                "best[height<=1080][ext=mp4]/best[height<=1080]/best"
            ),
            "merge_output_format": "mp4",
            "outtmpl": out_template,
            "max_filesize": self.settings.max_upload_size_bytes,
            "retries": 2,
        }
        if ffmpeg_loc:
            dl_opts["ffmpeg_location"] = ffmpeg_loc

        try:
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                ydl.download([url])
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"YouTube download failed ({str(exc)[:220]}). "
                    "Please download the video from YouTube Studio and use file upload."
                ),
            ) from exc

        expected_mp4 = self.settings.uploads_dir / f"{video_id}_{safe_stem}.mp4"
        if expected_mp4.exists():
            return expected_mp4, yt_title, f"{safe_stem}.mp4"

        matches = sorted(self.settings.uploads_dir.glob(f"{video_id}_*"))
        if not matches:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Download completed but output file was not found.",
            )
        chosen = matches[0]
        return chosen, yt_title, f"{safe_stem}{chosen.suffix}"

    def _download_direct_http(self, url: str, video_id: str) -> tuple[Path, Optional[str], str]:
        parsed = urlparse(url)
        raw_name = Path(parsed.path).name or f"video_{video_id[:8]}.mp4"
        ext = Path(raw_name).suffix.lower()
        if ext not in self.settings.allowed_extensions_set:
            ext = ".mp4"
            raw_name = f"{Path(raw_name).stem or 'imported_video'}{ext}"

        safe_name = sanitize_filename(raw_name)
        dest_path = ensure_within_directory(
            self.settings.uploads_dir / f"{video_id}_{safe_name}",
            self.settings.uploads_dir,
        )

        total = 0
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
                resp.raise_for_status()
                content_type = (resp.headers.get("content-type") or "").lower()
                if "text/html" in content_type:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="The provided URL returned a webpage (HTML), not a direct video file.",
                    )
                with dest_path.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=CHUNK_SIZE):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > self.settings.max_upload_size_bytes:
                            raise HTTPException(
                                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                                detail=f"Video exceeds max size limit of {self.settings.max_upload_size_mb} MB.",
                            )
                        out.write(chunk)
        except HTTPException:
            self._safe_unlink(dest_path)
            raise
        except httpx.HTTPError as exc:
            self._safe_unlink(dest_path)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to download video from URL: {exc}",
            ) from exc

        return dest_path, Path(raw_name).stem.replace("_", " ").strip() or None, safe_name

    @staticmethod
    def _compute_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                buf = fh.read(CHUNK_SIZE)
                if not buf:
                    break
                h.update(buf)
        return h.hexdigest()

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
