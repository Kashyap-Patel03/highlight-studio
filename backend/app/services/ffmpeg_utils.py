"""FFmpeg and FFprobe discovery and safe subprocess execution helpers."""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class FFmpegError(RuntimeError):
    """Raised when an FFmpeg/FFprobe command fails."""


def get_ffmpeg_binary() -> str:
    settings = get_settings()
    if settings.ffmpeg_path and Path(settings.ffmpeg_path).exists():
        return settings.ffmpeg_path

    found = shutil.which("ffmpeg")
    if found:
        return found

    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise FFmpegError(
            "FFmpeg binary not found. Install FFmpeg or `imageio-ffmpeg`."
        ) from exc


def get_ffprobe_binary() -> Optional[str]:
    settings = get_settings()
    if settings.ffprobe_path and Path(settings.ffprobe_path).exists():
        return settings.ffprobe_path

    found = shutil.which("ffprobe")
    if found:
        return found

    # Check alongside configured/bundled ffmpeg binary
    try:
        ffmpeg_bin = Path(get_ffmpeg_binary())
        candidate = ffmpeg_bin.with_name(
            "ffprobe.exe" if os.name == "nt" else "ffprobe"
        )
        if candidate.exists():
            return str(candidate)
    except FFmpegError:
        pass
    return None


def ffmpeg_available() -> dict[str, object]:
    try:
        ff = get_ffmpeg_binary()
    except FFmpegError:
        ff = None
    fp = get_ffprobe_binary()
    return {
        "ffmpeg_available": ff is not None,
        "ffmpeg_path": ff,
        "ffprobe_available": fp is not None,
        "ffprobe_path": fp,
    }


def run_ffmpeg(args: list[str], timeout: int = 1800, check: bool = True) -> subprocess.CompletedProcess[str]:
    binary = get_ffmpeg_binary()
    cmd = [binary, "-hide_banner", "-y", *args]
    logger.debug("Running FFmpeg: %s", " ".join(cmd))
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"FFmpeg timed out after {timeout}s") from exc

    if check and result.returncode != 0:
        tail = (result.stderr or result.stdout or "")[-1200:]
        raise FFmpegError(f"FFmpeg exited with code {result.returncode}: {tail}")
    return result


def parse_ffmpeg_probe_output(stderr: str) -> dict[str, object]:
    """Parse duration, video stream, audio stream, and bitrate from `ffmpeg -i` stderr."""
    info: dict[str, object] = {
        "duration_seconds": None,
        "bitrate_kbps": None,
        "width": None,
        "height": None,
        "fps": None,
        "video_codec": None,
        "audio_codec": None,
        "has_audio": False,
        "has_video": False,
    }

    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if dur_match:
        h, m, s = dur_match.groups()
        info["duration_seconds"] = round(int(h) * 3600 + int(m) * 60 + float(s), 3)

    br_match = re.search(r"bitrate:\s*(\d+)\s*kb/s", stderr)
    if br_match:
        info["bitrate_kbps"] = int(br_match.group(1))

    vid_match = re.search(r"Stream #.*Video:\s*([A-Za-z0-9_]+).*?,\s*(\d{2,5})x(\d{2,5})", stderr)
    if vid_match:
        info["has_video"] = True
        info["video_codec"] = vid_match.group(1)
        info["width"] = int(vid_match.group(2))
        info["height"] = int(vid_match.group(3))

    fps_match = re.search(r"Video:.*?(\d+(?:\.\d+)?)\s*fps", stderr)
    if not fps_match:
        fps_match = re.search(r"Video:.*?(\d+(?:\.\d+)?)\s*tbr", stderr)
    if fps_match:
        info["fps"] = round(float(fps_match.group(1)), 3)

    aud_match = re.search(r"Stream #.*Audio:\s*([A-Za-z0-9_]+)", stderr)
    if aud_match:
        info["has_audio"] = True
        info["audio_codec"] = aud_match.group(1)

    return info
