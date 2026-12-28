"""Phase 2 tests: metadata extraction, scene detection, and frame/thumbnail extraction."""
from __future__ import annotations

from pathlib import Path

from app.services.frame_extraction_service import FrameExtractionService
from app.services.scene_detection_service import SceneDetectionService
from app.services.video_metadata_service import VideoMetadataService


def test_metadata_extraction(sample_video_path: Path):
    meta = VideoMetadataService().extract_metadata(sample_video_path)
    assert meta.width == 640
    assert meta.height == 360
    assert meta.fps >= 23.0
    assert meta.has_audio is True
    assert 8.5 <= meta.duration_seconds <= 9.6


def test_scene_detection_and_frame_extraction(sample_video_path: Path):
    meta = VideoMetadataService().extract_metadata(sample_video_path)
    scenes = SceneDetectionService(threshold=20.0, min_scene_len=1.5, max_scene_len=15.0).detect_scenes(
        sample_video_path, meta.duration_seconds
    )
    assert len(scenes) >= 2
    assert scenes[0].start_time == 0.0
    assert abs(scenes[-1].end_time - meta.duration_seconds) <= 0.2

    metrics = FrameExtractionService(keyframes_per_scene=2).extract_for_scenes(
        sample_video_path, "phase2_test", scenes
    )
    assert len(metrics) == len(scenes)
    for m in metrics:
        assert m.thumbnail_path and Path(m.thumbnail_path).exists()
        assert len(m.keyframe_paths) >= 1
        assert len(m.color_histogram) == 32
