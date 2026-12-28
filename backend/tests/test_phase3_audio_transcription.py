"""Phase 3 tests: FFmpeg audio extraction, librosa/RMS analysis, and transcript boundary snapping."""
from __future__ import annotations

from pathlib import Path

from app.models.transcript import Transcript
from app.services.audio_processing_service import AudioProcessingService
from app.services.scene_detection_service import DetectedSceneBoundary
from app.services.transcription_service import TranscriptionService


def test_audio_extraction_and_analysis(sample_video_path: Path):
    svc = AudioProcessingService()
    wav = svc.extract_audio_wav(sample_video_path, "phase3_test")
    assert wav is not None and wav.exists()

    boundaries = [
        DetectedSceneBoundary(0, 0.0, 3.0),
        DetectedSceneBoundary(1, 3.0, 6.0),
        DetectedSceneBoundary(2, 6.0, 9.0),
    ]
    metrics = svc.analyze_scenes(wav, boundaries)
    assert len(metrics) == 3
    for m in metrics:
        assert -60.0 <= m.audio_energy_db <= 0.0
        assert 0.0 <= m.silence_ratio <= 1.0


def test_silence_ratio_detects_quiet_segment(sample_wav_path: Path):
    svc = AudioProcessingService()
    boundaries = [
        DetectedSceneBoundary(0, 0.0, 2.0),  # loud tone
        DetectedSceneBoundary(1, 2.0, 3.0),  # silence
    ]
    metrics = svc.analyze_scenes(sample_wav_path, boundaries)
    assert metrics[1].silence_ratio > metrics[0].silence_ratio
    assert metrics[1].silence_ratio >= 0.8


def test_sentence_boundary_snapping():
    segs = [
        Transcript(video_id="v1", segment_index=0, start_time=4.0, end_time=10.0, text="Welcome to our factory tour."),
        Transcript(video_id="v1", segment_index=1, start_time=10.2, end_time=16.0, text="Here is our automated line."),
    ]
    # Clip end cuts slightly inside seg 0 (at 9.1s -> should snap to 10.0s)
    s, e = TranscriptionService.snap_to_sentence_boundaries(0.0, 9.1, segs, min_bound=0.0, max_bound=30.0, max_pad=1.5)
    assert e == 10.0
    assert s == 0.0
