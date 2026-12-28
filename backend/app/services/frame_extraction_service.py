"""FrameExtractionService: samples representative frames, thumbnails, and CV metrics per scene."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from app.core.config import get_settings
from app.services.scene_detection_service import DetectedSceneBoundary

logger = logging.getLogger(__name__)


@dataclass
class SceneVisualMetrics:
    scene_index: int
    thumbnail_path: Optional[str]
    keyframe_paths: list[str]
    avg_brightness: float
    avg_contrast: float
    avg_saturation: float
    avg_motion: float
    blur_score: float
    face_count_avg: float
    color_histogram: list[float]


class FrameExtractionService:
    def __init__(self, keyframes_per_scene: Optional[int] = None):
        settings = get_settings()
        self.settings = settings
        self.keyframes_per_scene = (
            keyframes_per_scene if keyframes_per_scene is not None else settings.keyframes_per_scene
        )
        self._face_cascade = self._load_face_cascade()

    def extract_for_scenes(
        self,
        video_path: Path,
        video_id: str,
        boundaries: list[DetectedSceneBoundary],
        progress_cb: Optional[Callable[[float, str], None]] = None,
    ) -> list[SceneVisualMetrics]:
        out_dir = self.settings.thumbnails_dir / video_id
        out_dir.mkdir(parents=True, exist_ok=True)

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video for frame extraction: {video_path}")

        results: list[SceneVisualMetrics] = []
        total = max(1, len(boundaries))
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

            for idx, scene in enumerate(boundaries):
                sample_times = self._sample_timestamps(scene.start_time, scene.end_time, self.keyframes_per_scene)
                frames: list[np.ndarray] = []
                kf_paths: list[str] = []

                for k, ts in enumerate(sample_times):
                    frame_no = max(0, int(ts * fps))
                    if total_frames > 0:
                        frame_no = min(frame_no, total_frames - 1)
                    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        continue
                    resized = self._resize_max_width(frame, 640)
                    frames.append(resized)
                    kf_path = out_dir / f"scene_{scene.scene_index:04d}_kf_{k}.jpg"
                    cv2.imwrite(str(kf_path), resized, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                    kf_paths.append(str(kf_path))

                # Primary thumbnail = middle frame
                thumb_path: Optional[str] = None
                if kf_paths:
                    mid_idx = len(kf_paths) // 2
                    thumb_src = out_dir / f"scene_{scene.scene_index:04d}_thumb.jpg"
                    cv2.imwrite(str(thumb_src), frames[mid_idx], [int(cv2.IMWRITE_JPEG_QUALITY), 86])
                    thumb_path = str(thumb_src)

                metrics = self._compute_metrics(scene.scene_index, frames, thumb_path, kf_paths)
                results.append(metrics)

                if progress_cb and (idx % 3 == 0 or idx == total - 1):
                    progress_cb((idx + 1) / total, f"Extracted frames for scene {idx + 1}/{total}")
        finally:
            cap.release()
        return results

    def _compute_metrics(
        self,
        scene_index: int,
        frames: list[np.ndarray],
        thumb_path: Optional[str],
        kf_paths: list[str],
    ) -> SceneVisualMetrics:
        if not frames:
            return SceneVisualMetrics(
                scene_index=scene_index,
                thumbnail_path=thumb_path,
                keyframe_paths=kf_paths,
                avg_brightness=0.0,
                avg_contrast=0.0,
                avg_saturation=0.0,
                avg_motion=0.0,
                blur_score=0.0,
                face_count_avg=0.0,
                color_histogram=[],
            )

        brightness_vals: list[float] = []
        contrast_vals: list[float] = []
        sat_vals: list[float] = []
        blur_vals: list[float] = []
        face_vals: list[float] = []
        grays: list[np.ndarray] = []
        hists: list[np.ndarray] = []

        for frame in frames:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            grays.append(cv2.resize(gray, (160, 90)))
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

            brightness_vals.append(float(np.mean(gray)))
            contrast_vals.append(float(np.std(gray)))
            sat_vals.append(float(np.mean(hsv[:, :, 1])))
            blur_vals.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

            if self._face_cascade is not None:
                small_gray = cv2.resize(gray, (320, 180))
                faces = self._face_cascade.detectMultiScale(
                    small_gray, scaleFactor=1.15, minNeighbors=4, minSize=(22, 22)
                )
                face_vals.append(float(len(faces)))
            else:
                face_vals.append(0.0)

            hist = cv2.calcHist([hsv], [0, 1], None, [8, 4], [0, 180, 0, 256]).flatten()
            norm = float(np.linalg.norm(hist))
            if norm > 0:
                hist = hist / norm
            hists.append(hist)

        motion_vals: list[float] = []
        for i in range(1, len(grays)):
            diff = cv2.absdiff(grays[i], grays[i - 1])
            motion_vals.append(float(np.mean(diff)))

        mean_hist = np.mean(hists, axis=0)
        mean_hist = [round(float(x), 4) for x in mean_hist.tolist()]

        return SceneVisualMetrics(
            scene_index=scene_index,
            thumbnail_path=thumb_path,
            keyframe_paths=kf_paths,
            avg_brightness=round(float(np.mean(brightness_vals)), 2),
            avg_contrast=round(float(np.mean(contrast_vals)), 2),
            avg_saturation=round(float(np.mean(sat_vals)), 2),
            avg_motion=round(float(np.mean(motion_vals)) if motion_vals else 0.0, 2),
            blur_score=round(float(np.mean(blur_vals)), 2),
            face_count_avg=round(float(np.mean(face_vals)), 2),
            color_histogram=mean_hist,
        )

    @staticmethod
    def _sample_timestamps(start: float, end: float, count: int) -> list[float]:
        dur = max(0.01, end - start)
        if count <= 1:
            return [start + dur * 0.5]
        margin = min(0.25, dur * 0.15)
        span = max(0.01, dur - 2 * margin)
        return [start + margin + span * (i / (count - 1)) for i in range(count)]

    @staticmethod
    def _resize_max_width(frame: np.ndarray, max_width: int) -> np.ndarray:
        h, w = frame.shape[:2]
        if w <= max_width:
            return frame
        scale = max_width / float(w)
        return cv2.resize(frame, (max_width, max(2, int(h * scale))), interpolation=cv2.INTER_AREA)

    @staticmethod
    def _load_face_cascade():
        try:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            clf = cv2.CascadeClassifier(cascade_path)
            if not clf.empty():
                return clf
        except Exception:
            pass
        return None
