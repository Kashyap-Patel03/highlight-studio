"""Local lightweight Vision-Language analyzer using OpenCV visual features and scene context."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.providers.base import VisualSceneInsight, VLMProvider


class LocalVLMProvider(VLMProvider):
    """Memory-friendly local visual scene understanding provider (works without GPU/API keys)."""

    name = "local-cv-vlm"

    def analyze_scene_frames(
        self, frame_paths: list[Path], scene_context: dict[str, Any]
    ) -> VisualSceneInsight:
        category = str(scene_context.get("category") or "general").lower()
        brightness = float(scene_context.get("avg_brightness") or 0.0)
        contrast = float(scene_context.get("avg_contrast") or 0.0)
        saturation = float(scene_context.get("avg_saturation") or 0.0)
        motion = float(scene_context.get("avg_motion") or 0.0)
        blur = float(scene_context.get("blur_score") or 0.0)
        faces = float(scene_context.get("face_count_avg") or 0.0)
        transcript = str(scene_context.get("transcript_text") or "").strip()

        edge_density = 0.0
        dominant_palette = "balanced"
        if frame_paths:
            sample_frame = cv2.imread(str(frame_paths[len(frame_paths) // 2]))
            if sample_frame is not None:
                gray = cv2.cvtColor(sample_frame, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 80, 160)
                edge_density = float(np.mean(edges > 0))
                b, g, r = [float(np.mean(sample_frame[:, :, i])) for i in range(3)]
                if r > b + 20 and r > g + 10:
                    dominant_palette = "warm-lit"
                elif b > r + 20:
                    dominant_palette = "cool-toned"
                elif g > r + 15 and g > b + 15:
                    dominant_palette = "natural-green"

        # Infer visual subject & action
        if faces >= 1.5:
            main_subject = "Group of people / speakers"
            action = "Conversation, presentation, or collaborative activity"
        elif faces >= 0.4:
            main_subject = "Presenter or primary subject"
            action = "Speaking to camera or demonstrating a process"
        elif motion >= 14.0:
            main_subject = "Dynamic moving action"
            action = "High-movement sequence or camera tracking shot"
        elif edge_density >= 0.12:
            main_subject = "Detailed environment / equipment"
            action = "Close inspection of machinery, objects, or structured workspace"
        else:
            main_subject = "Wide / establishing view"
            action = "Steady establishing footage showing overall setting"

        # Lighting & focus descriptor
        if brightness < 55:
            lighting = "low-light"
        elif brightness > 205:
            lighting = "brightly exposed"
        else:
            lighting = "well-exposed"

        sharpness = "sharp" if blur >= 110 else ("moderately clear" if blur >= 40 else "soft-focus")

        # Visual interest heuristic (0–100)
        sharp_score = min(100.0, (blur / 240.0) * 100.0)
        exposure_penalty = max(0.0, abs(brightness - 128.0) - 35.0) * 0.7
        contrast_score = min(100.0, (contrast / 65.0) * 100.0)
        sat_score = min(100.0, (saturation / 120.0) * 100.0)
        motion_score = min(100.0, (motion / 22.0) * 100.0)
        face_bonus = 18.0 if faces >= 0.4 else 0.0
        detail_bonus = min(14.0, edge_density * 90.0)

        visual_hint = (
            0.24 * sharp_score
            + 0.22 * contrast_score
            + 0.16 * sat_score
            + 0.20 * motion_score
            + face_bonus
            + detail_bonus
            - exposure_penalty
        )
        visual_hint = max(10.0, min(98.0, visual_hint))

        description = (
            f"{lighting.capitalize()}, {sharpness} {dominant_palette} frame featuring "
            f"{main_subject.lower()} with {'active' if motion >= 9 else 'steady'} visual pacing."
        )
        if transcript:
            snippet = transcript[:120] + ("..." if len(transcript) > 120 else "")
            description += f' Accompanying dialogue: "{snippet}"'

        keywords = [category, dominant_palette, sharpness]
        if faces >= 0.4:
            keywords.append("people")
        if motion >= 12.0:
            keywords.append("action")
        if edge_density >= 0.12:
            keywords.append("detailed")

        return VisualSceneInsight(
            main_subject=main_subject,
            important_action=action,
            visual_description=description,
            visual_interest_hint=round(visual_hint, 2),
            category_tag=category,
            keywords=keywords,
            provider_meta={
                "provider": self.name,
                "edge_density": round(edge_density, 4),
                "palette": dominant_palette,
                "frames_analyzed": len(frame_paths),
            },
        )
