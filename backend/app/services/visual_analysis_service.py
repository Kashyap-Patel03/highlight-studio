"""VisualAnalysisService: runs configured VLM provider on representative scene keyframes."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from app.models.scene import Scene
from app.providers.base import VisualSceneInsight, VLMProvider
from app.providers.factory import get_vlm_provider


class VisualAnalysisService:
    def __init__(self, provider: Optional[VLMProvider] = None):
        self.provider = provider or get_vlm_provider()

    def analyze_scene(
        self, scene: Scene, video_category: str, transcript_text: str
    ) -> VisualSceneInsight:
        frame_paths = [Path(p) for p in (scene.keyframe_paths or []) if p]
        context: dict[str, Any] = {
            "category": video_category,
            "scene_index": scene.scene_index,
            "start_time": scene.start_time,
            "end_time": scene.end_time,
            "duration": scene.duration,
            "avg_brightness": scene.avg_brightness,
            "avg_contrast": scene.avg_contrast,
            "avg_saturation": scene.avg_saturation,
            "avg_motion": scene.avg_motion,
            "blur_score": scene.blur_score,
            "face_count_avg": scene.face_count_avg,
            "transcript_text": transcript_text,
        }
        return self.provider.analyze_scene_frames(frame_paths, context)
