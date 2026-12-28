"""VideoMetadataService: extracts technical metadata and poster frames via FFprobe/FFmpeg/OpenCV."""
from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2

from app.core.config import get_settings
from app.services.ffmpeg_utils import (
    FFmpegError,
    get_ffmpeg_binary,
    get_ffprobe_binary,
    parse_ffmpeg_probe_output,
    run_ffmpeg,
)

logger = logging.getLogger(__name__)


@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int
    height: int
    fps: float
    video_codec: str
    audio_codec: Optional[str]
    bitrate_kbps: Optional[int]
    has_audio: bool
    file_size_bytes: int


class VideoMetadataError(ValueError):
    """Raised when a file cannot be decoded as a valid video."""


class VideoMetadataService:
    def extract_metadata(self, file_path: Path) -> VideoMetadata:
        if not file_path.exists() or file_path.stat().st_size == 0:
            raise VideoMetadataError("Video file is missing or empty.")

        file_size = file_path.stat().st_size
        ffprobe_bin = get_ffprobe_binary()
        if ffprobe_bin:
            meta = self._probe_with_ffprobe(ffprobe_bin, file_path, file_size)
            if meta:
                return meta

        meta = self._probe_with_ffmpeg(file_path, file_size)
        if meta:
            return meta

        meta = self._probe_with_opencv(file_path, file_size)
        if meta:
            return meta

        raise VideoMetadataError("Corrupted or unsupported video file; could not read streams.")

    def _probe_with_ffprobe(
        self, ffprobe_bin: str, file_path: Path, file_size: int
    ) -> Optional[VideoMetadata]:
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(file_path),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=60,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return None
            data = json.loads(proc.stdout)
        except Exception as exc:
            logger.warning("ffprobe failed for %s: %s", file_path.name, exc)
            return None

        streams = data.get("streams", [])
        fmt = data.get("format", {})
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if not video_stream:
            return None

        duration = float(fmt.get("duration") or video_stream.get("duration") or 0.0)
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
        fps = self._parse_fraction(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
        bitrate_raw = fmt.get("bit_rate")
        bitrate_kbps = int(int(bitrate_raw) / 1000) if bitrate_raw else None

        if duration <= 0 or width <= 0 or height <= 0:
            return None

        return VideoMetadata(
            duration_seconds=round(duration, 3),
            width=width,
            height=height,
            fps=round(fps or 30.0, 3),
            video_codec=str(video_stream.get("codec_name") or "unknown"),
            audio_codec=str(audio_stream.get("codec_name")) if audio_stream else None,
            bitrate_kbps=bitrate_kbps,
            has_audio=audio_stream is not None,
            file_size_bytes=file_size,
        )

    def _probe_with_ffmpeg(self, file_path: Path, file_size: int) -> Optional[VideoMetadata]:
        try:
            binary = get_ffmpeg_binary()
            proc = subprocess.run(
                [binary, "-hide_banner", "-i", str(file_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            info = parse_ffmpeg_probe_output(proc.stderr or "")
        except FFmpegError:
            return None
        except Exception as exc:
            logger.warning("ffmpeg probe failed for %s: %s", file_path.name, exc)
            return None

        if not info.get("has_video") or not info.get("duration_seconds"):
            return None

        return VideoMetadata(
            duration_seconds=float(info["duration_seconds"]),  # type: ignore[arg-type]
            width=int(info["width"] or 0),  # type: ignore[arg-type]
            height=int(info["height"] or 0),  # type: ignore[arg-type]
            fps=float(info["fps"] or 30.0),  # type: ignore[arg-type]
            video_codec=str(info["video_codec"] or "unknown"),
            audio_codec=str(info["audio_codec"]) if info.get("audio_codec") else None,
            bitrate_kbps=int(info["bitrate_kbps"]) if info.get("bitrate_kbps") else None,  # type: ignore[arg-type]
            has_audio=bool(info["has_audio"]),
            file_size_bytes=file_size,
        )

    def _probe_with_opencv(self, file_path: Path, file_size: int) -> Optional[VideoMetadata]:
        cap = cv2.VideoCapture(str(file_path))
        try:
            if not cap.isOpened():
                return None
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
            if width <= 0 or height <= 0 or fps <= 0 or frames <= 0:
                return None
            ok, _ = cap.read()
            if not ok:
                return None
            return VideoMetadata(
                duration_seconds=round(frames / fps, 3),
                width=width,
                height=height,
                fps=round(fps, 3),
                video_codec="unknown",
                audio_codec=None,
                bitrate_kbps=None,
                has_audio=False,
                file_size_bytes=file_size,
            )
        finally:
            cap.release()

    def generate_poster(self, file_path: Path, video_id: str, seek_seconds: float = 1.0) -> Optional[Path]:
        settings = get_settings()
        poster_path = settings.thumbnails_dir / f"{video_id}_poster.jpg"
        try:
            run_ffmpeg(
                [
                    "-ss",
                    f"{max(0.0, seek_seconds):.2f}",
                    "-i",
                    str(file_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(960,iw)':-2",
                    "-q:v",
                    "3",
                    str(poster_path),
                ],
                timeout=60,
            )
            if poster_path.exists() and poster_path.stat().st_size > 0:
                return poster_path
        except Exception as exc:
            logger.warning("FFmpeg poster generation failed, trying OpenCV: %s", exc)

        cap = cv2.VideoCapture(str(file_path))
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(seek_seconds * fps))
            ok, frame = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = cap.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                if w > 960:
                    scale = 960.0 / w
                    frame = cv2.resize(frame, (960, int(h * scale)))
                cv2.imwrite(str(poster_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                return poster_path
        finally:
            cap.release()
        return None

    @staticmethod
    def _parse_fraction(val: Optional[str]) -> float:
        if not val:
            return 0.0
        if "/" in val:
            num, den = val.split("/", 1)
            try:
                d = float(den)
                return float(num) / d if d != 0 else 0.0
            except ValueError:
                return 0.0
        try:
            return float(val)
        except ValueError:
            return 0.0
