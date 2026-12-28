"""AudioProcessingService: extracts audio via FFmpeg and analyzes energy/silence/onsets with librosa."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf

from app.core.config import get_settings
from app.services.ffmpeg_utils import FFmpegError, run_ffmpeg
from app.services.scene_detection_service import DetectedSceneBoundary

logger = logging.getLogger(__name__)


@dataclass
class SceneAudioMetrics:
    scene_index: int
    audio_energy_db: float
    silence_ratio: float
    onset_density: float


class AudioProcessingService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def extract_audio_wav(self, video_path: Path, video_id: str, sample_rate: int = 16000) -> Optional[Path]:
        out_path = self.settings.audio_dir / f"{video_id}.wav"
        try:
            run_ffmpeg(
                [
                    "-i",
                    str(video_path),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    str(sample_rate),
                    "-c:a",
                    "pcm_s16le",
                    str(out_path),
                ],
                timeout=900,
            )
            if out_path.exists() and out_path.stat().st_size > 44:
                return out_path
        except FFmpegError as exc:
            logger.info("No extractable audio track for %s (%s)", video_id, exc)
        return None

    def analyze_scenes(
        self, audio_path: Optional[Path], boundaries: list[DetectedSceneBoundary], fast_mode: bool = False
    ) -> list[SceneAudioMetrics]:
        if audio_path is None or not audio_path.exists():
            return [
                SceneAudioMetrics(
                    scene_index=b.scene_index,
                    audio_energy_db=-60.0,
                    silence_ratio=1.0,
                    onset_density=0.0,
                )
                for b in boundaries
            ]

        metrics: list[SceneAudioMetrics] = []
        use_librosa = False
        if not fast_mode:
            try:
                import librosa  # type: ignore  # noqa: F401

                use_librosa = True
            except Exception:
                use_librosa = False

        # Stream audio per scene using soundfile seek (keeps RAM tiny for 40-min videos!)
        try:
            with sf.SoundFile(str(audio_path)) as audio_file:
                sr = audio_file.samplerate
                total_frames = len(audio_file)

                for b in boundaries:
                    start_frame = max(0, min(total_frames, int(b.start_time * sr)))
                    end_frame = max(start_frame, min(total_frames, int(b.end_time * sr)))
                    n_frames = end_frame - start_frame
                    if n_frames <= 0:
                        metrics.append(SceneAudioMetrics(b.scene_index, -60.0, 1.0, 0.0))
                        continue

                    audio_file.seek(start_frame)
                    y = audio_file.read(n_frames, dtype="float32", always_2d=False)
                    if y.ndim > 1:
                        y = np.mean(y, axis=1)

                    energy_db, silence_ratio, onset_density = self._compute_segment_metrics(
                        y, sr, use_librosa
                    )
                    metrics.append(
                        SceneAudioMetrics(
                            scene_index=b.scene_index,
                            audio_energy_db=round(energy_db, 2),
                            silence_ratio=round(silence_ratio, 3),
                            onset_density=round(onset_density, 3),
                        )
                    )
        except Exception as exc:
            logger.warning("Audio analysis failed for %s: %s", audio_path.name, exc)
            return [
                SceneAudioMetrics(b.scene_index, -40.0, 0.5, 0.0) for b in boundaries
            ]

        return metrics

    @staticmethod
    def _compute_segment_metrics(y: np.ndarray, sr: int, use_librosa: bool) -> tuple[float, float, float]:
        if len(y) == 0:
            return -60.0, 1.0, 0.0

        rms = float(np.sqrt(np.mean(np.square(y)) + 1e-12))
        energy_db = float(20.0 * np.log10(max(rms, 1e-6)))
        energy_db = max(-60.0, min(0.0, energy_db))

        # Frame-level silence ratio (50 ms windows)
        win = max(1, int(sr * 0.05))
        trimmed_len = (len(y) // win) * win
        if trimmed_len > 0:
            frames = y[:trimmed_len].reshape(-1, win)
            frame_rms = np.sqrt(np.mean(np.square(frames), axis=1) + 1e-12)
            silence_ratio = float(np.mean(frame_rms < 0.012))
        else:
            silence_ratio = 1.0 if rms < 0.012 else 0.0

        duration = max(0.05, len(y) / float(sr))
        onset_density = 0.0
        if use_librosa and len(y) > sr * 0.3:
            try:
                import librosa  # type: ignore

                onsets = librosa.onset.onset_detect(y=y, sr=sr, units="time")
                onset_density = float(len(onsets) / duration)
            except Exception:
                onset_density = 0.0
        elif trimmed_len > win * 2:
            # Fast energy-flux onset proxy when librosa isn't available
            diffs = np.diff(frame_rms)
            peaks = diffs > (float(np.std(diffs)) * 1.5 + 0.005)
            onset_density = float(np.sum(peaks) / duration)

        return energy_db, silence_ratio, min(15.0, onset_density)
