"""OpenAI-compatible Vision-Language provider (supports OpenAI GPT-4o, Ollama, vLLM, etc.)."""
from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.providers.base import VisualSceneInsight, VLMProvider
from app.providers.vlm_local import LocalVLMProvider

logger = logging.getLogger(__name__)


class OpenAICompatibleVLMProvider(VLMProvider):
    name = "openai-vlm"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.fallback = LocalVLMProvider()

    def analyze_scene_frames(
        self, frame_paths: list[Path], scene_context: dict[str, Any]
    ) -> VisualSceneInsight:
        if not self.settings.openai_api_key or not frame_paths:
            return self.fallback.analyze_scene_frames(frame_paths, scene_context)

        max_frames = max(1, min(self.settings.vlm_max_frames_per_scene, len(frame_paths)))
        selected = frame_paths[:max_frames]

        content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "Analyze these representative video scene keyframes and respond ONLY with valid JSON "
                    "having keys: main_subject (str), important_action (str), visual_description (str), "
                    "visual_interest_hint (0-100 number), category_tag (str), keywords (list of short str). "
                    f"Video category: {scene_context.get('category', 'general')}. "
                    f"Transcript snippet: {str(scene_context.get('transcript_text', ''))[:400]}"
                ),
            }
        ]
        for fp in selected:
            if fp.exists():
                b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"},
                    }
                )

        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_vlm_model,
            "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
            "max_tokens": 300,
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
            return VisualSceneInsight(
                main_subject=str(parsed.get("main_subject") or "Scene subject")[:255],
                important_action=str(parsed.get("important_action") or "Visual activity")[:500],
                visual_description=str(parsed.get("visual_description") or ""),
                visual_interest_hint=float(max(0.0, min(100.0, parsed.get("visual_interest_hint", 60.0)))),
                category_tag=str(parsed.get("category_tag") or scene_context.get("category", "general"))[:80],
                keywords=[str(k)[:40] for k in (parsed.get("keywords") or [])][:10],
                provider_meta={"provider": self.name, "model": self.settings.openai_vlm_model},
            )
        except Exception as exc:
            logger.warning("OpenAI VLM failed (%s); falling back to local analyzer", exc)
            return self.fallback.analyze_scene_frames(frame_paths, scene_context)
