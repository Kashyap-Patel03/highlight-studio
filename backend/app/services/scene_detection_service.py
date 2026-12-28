"""SceneDetectionService: detects scene boundaries using PySceneDetect with OpenCV fallback."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class DetectedSceneBoundary:
    scene_index: int
    start_time: float
    end_time: float

    @property
    def duration(self) -> float:
        return round(max(0.0, self.end_time - self.start_time), 3)


class SceneDetectionService:
    def __init__(
        self,
        threshold: Optional[float] = None,
        min_scene_len: Optional[float] = None,
        max_scene_len: Optional[float] = None,
    ):
        settings = get_settings()
        self.threshold = threshold if threshold is not None else settings.scene_detector_threshold
        self.min_scene_len = (
            min_scene_len if min_scene_len is not None else settings.min_scene_length_seconds
        )
        self.max_scene_len = (
            max_scene_len if max_scene_len is not None else settings.max_scene_length_seconds
        )

    def detect_scenes(
        self,
        video_path: Path,
        duration_seconds: float,
        progress_cb: Optional[Callable[[float, str], None]] = None,
    ) -> list[DetectedSceneBoundary]:
        if duration_seconds <= 0:
            raise ValueError("Video duration must be positive for scene detection.")

        boundaries: list[tuple[float, float]] = []
        try:
            boundaries = self._detect_with_pyscenedetect(video_path, duration_seconds, progress_cb)
        except Exception as exc:
            logger.warning("PySceneDetect failed on %s (%s); using OpenCV detector", video_path.name, exc)
            boundaries = self._detect_with_opencv(video_path, duration_seconds, progress_cb)

        if not boundaries:
            boundaries = [(0.0, duration_seconds)]

        normalized = self._normalize_boundaries(boundaries, duration_seconds)
        return [
            DetectedSceneBoundary(scene_index=idx, start_time=round(s, 3), end_time=round(e, 3))
            for idx, (s, e) in enumerate(normalized)
        ]

    def _detect_with_pyscenedetect(
        self,
        video_path: Path,
        duration_seconds: float,
        progress_cb: Optional[Callable[[float, str], None]],
    ) -> list[tuple[float, float]]:
        from scenedetect import ContentDetector, SceneManager, open_video

        video = open_video(str(video_path))
        fps = video.frame_rate or 25.0
        min_frames = max(1, int(self.min_scene_len * fps))

        scene_manager = SceneManager()
        scene_manager.add_detector(ContentDetector(threshold=self.threshold, min_scene_len=min_frames))

        if progress_cb:
            progress_cb(0.15, "Scanning frames with PySceneDetect...")

        # Downscale factor keeps memory footprint low for 1080p/4K 40-min videos
        scene_manager.auto_downscale = True
        if duration_seconds > 300:
            skip_frames = 5
        elif duration_seconds > 120:
            skip_frames = 2
        else:
            skip_frames = 0
        scene_manager.detect_scenes(video=video, frame_skip=skip_frames)
        scene_list = scene_manager.get_scene_list(start_in_scene=True)

        if progress_cb:
            progress_cb(0.9, f"Found {len(scene_list)} raw scene transitions")

        result: list[tuple[float, float]] = []
        for start, end in scene_list:
            s = float(start.get_seconds())
            e = float(end.get_seconds())
            if e > s:
                result.append((s, min(e, duration_seconds)))
        return result

    def _detect_with_opencv(
        self,
        video_path: Path,
        duration_seconds: float,
        progress_cb: Optional[Callable[[float, str], None]],
    ) -> list[tuple[float, float]]:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return [(0.0, duration_seconds)]

        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or (fps * duration_seconds))
            step = max(1, int(fps * 0.5))  # Sample ~2 frames per second
            prev_hist = None
            cuts: list[float] = [0.0]

            frame_idx = 0
            while frame_idx < total_frames:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                ok, frame = cap.read()
                if not ok:
                    break
                small = cv2.resize(frame, (160, 90))
                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
                cv2.normalize(hist, hist)
                if prev_hist is not None:
                    diff = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
                    ts = frame_idx / fps
                    if diff > 0.42 and (ts - cuts[-1]) >= self.min_scene_len:
                        cuts.append(ts)
                prev_hist = hist
                frame_idx += step
                if progress_cb and total_frames > 0 and (frame_idx // step) % 20 == 0:
                    progress_cb(min(0.9, frame_idx / total_frames), "Scanning video scenes...")

            cuts.append(duration_seconds)
            return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i]]
        finally:
            cap.release()

    def _normalize_boundaries(
        self, raw: list[tuple[float, float]], duration_seconds: float
    ) -> list[tuple[float, float]]:
        """Merge overly short fragments and split excessively long single-shot scenes."""
        raw_sorted = sorted(raw, key=lambda x: x[0])

        # 1. Merge short scenes into neighbor when possible
        merged: list[list[float]] = []
        for s, e in raw_sorted:
            s = max(0.0, s)
            e = min(duration_seconds, e)
            if e <= s:
                continue
            if not merged:
                merged.append([s, e])
            elif (e - s) < self.min_scene_len and len(merged) > 0:
                merged[-1][1] = e
            else:
                if s > merged[-1][1]:
                    merged[-1][1] = s
                merged.append([s, e])

        if not merged:
            merged = [[0.0, duration_seconds]]

        # Ensure full coverage [0, duration]
        merged[0][0] = 0.0
        merged[-1][1] = duration_seconds

        # 2. Split overly long scenes into manageable analysis segments
        final: list[tuple[float, float]] = []
        for s, e in merged:
            seg_len = e - s
            if seg_len <= self.max_scene_len:
                final.append((s, e))
            else:
                parts = max(2, int(np.ceil(seg_len / self.max_scene_len)))
                chunk = seg_len / parts
                for i in range(parts):
                    ps = s + i * chunk
                    pe = e if i == parts - 1 else s + (i + 1) * chunk
                    final.append((ps, pe))
        return final
