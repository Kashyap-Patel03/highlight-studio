"""Tests for export file-size budget calculation and max_file_size_mb validation."""
from __future__ import annotations

from pathlib import Path

from app.services.export_validation_service import ExportValidationService
from app.services.video_rendering_service import VideoRenderingService


def test_target_bitrate_keeps_10min_under_180mb():
    # 600s video capped at 180 MB with 128 kbps AAC audio
    v_kbps = VideoRenderingService._compute_target_video_kbps(600.0, 180.0, audio_kbps=128)
    assert v_kbps is not None
    # Estimated total size (video + audio) must be comfortably under 180 MB
    estimated_mb = ((v_kbps + 128) * 1000.0 * 600.0) / 8.0 / (1024.0 * 1024.0)
    assert estimated_mb < 175.0
    assert v_kbps > 1800  # Still high crisp quality for 10 min!


def test_validation_checks_max_file_size_mb(sample_video_path: Path):
    validator = ExportValidationService()
    ok_res = validator.validate(
        file_path=sample_video_path,
        expected_duration_seconds=9.0,
        expected_width=640,
        expected_height=360,
        max_file_size_mb=180.0,
    )
    size_check = next(c for c in ok_res.report["checks"] if c["name"] == "max_file_size_check")
    assert size_check["passed"] is True

    tiny_res = validator.validate(
        file_path=sample_video_path,
        expected_duration_seconds=9.0,
        expected_width=640,
        expected_height=360,
        max_file_size_mb=0.001,
    )
    assert tiny_res.passed is False
    tiny_check = next(c for c in tiny_res.report["checks"] if c["name"] == "max_file_size_check")
    assert tiny_check["passed"] is False
