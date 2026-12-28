"""ExportValidationService: validates rendered MP4 duration, codecs, dimensions, and integrity."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.services.video_metadata_service import VideoMetadataError, VideoMetadataService


@dataclass
class ExportValidationResult:
    passed: bool
    file_size_bytes: int
    actual_duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None
    report: dict


class ExportValidationService:
    def __init__(self, metadata_service: VideoMetadataService | None = None):
        self.metadata_service = metadata_service or VideoMetadataService()

    def validate(
        self,
        file_path: Path,
        expected_duration_seconds: float,
        expected_width: int,
        expected_height: int,
        tolerance_seconds: float = 2.5,
        max_file_size_mb: float | None = None,
    ) -> ExportValidationResult:
        checks: list[dict] = []

        if not file_path.exists():
            return ExportValidationResult(
                passed=False,
                file_size_bytes=0,
                actual_duration_seconds=None,
                width=None,
                height=None,
                fps=None,
                video_codec=None,
                audio_codec=None,
                report={"checks": [{"name": "file_exists", "passed": False, "detail": "Export file missing"}]},
            )

        size_bytes = file_path.stat().st_size
        checks.append({
            "name": "file_integrity_nonzero",
            "passed": size_bytes > 1024,
            "detail": f"File size: {size_bytes} bytes",
        })

        try:
            meta = self.metadata_service.extract_metadata(file_path)
        except VideoMetadataError as exc:
            checks.append({"name": "decodable_stream", "passed": False, "detail": str(exc)})
            return ExportValidationResult(
                passed=False,
                file_size_bytes=size_bytes,
                actual_duration_seconds=None,
                width=None,
                height=None,
                fps=None,
                video_codec=None,
                audio_codec=None,
                report={"checks": checks},
            )

        checks.append({"name": "decodable_stream", "passed": True, "detail": "Video container parsed successfully"})

        dur_delta = abs(meta.duration_seconds - expected_duration_seconds)
        checks.append({
            "name": "duration_check",
            "passed": dur_delta <= tolerance_seconds,
            "detail": f"Actual {meta.duration_seconds:.2f}s vs expected {expected_duration_seconds:.2f}s (Δ={dur_delta:.2f}s)",
        })

        dims_ok = meta.width == expected_width and meta.height == expected_height
        checks.append({
            "name": "dimensions_check",
            "passed": dims_ok,
            "detail": f"Actual {meta.width}x{meta.height} vs expected {expected_width}x{expected_height}",
        })

        checks.append({
            "name": "audio_stream_present",
            "passed": meta.has_audio,
            "detail": f"Audio codec: {meta.audio_codec or 'missing'}",
        })

        checks.append({
            "name": "h264_codec_check",
            "passed": "264" in (meta.video_codec or "").lower() or "avc" in (meta.video_codec or "").lower(),
            "detail": f"Video codec: {meta.video_codec}",
        })

        if max_file_size_mb is not None and max_file_size_mb > 0:
            size_mb = size_bytes / (1024 * 1024)
            checks.append({
                "name": "max_file_size_check",
                "passed": size_mb <= max_file_size_mb,
                "detail": f"File size {size_mb:.2f} MB vs limit {max_file_size_mb:.1f} MB",
            })

        passed = all(c["passed"] for c in checks)
        return ExportValidationResult(
            passed=passed,
            file_size_bytes=size_bytes,
            actual_duration_seconds=meta.duration_seconds,
            width=meta.width,
            height=meta.height,
            fps=meta.fps,
            video_codec=meta.video_codec,
            audio_codec=meta.audio_codec,
            report={
                "passed": passed,
                "duration_delta_seconds": round(dur_delta, 3),
                "checks": checks,
            },
        )
