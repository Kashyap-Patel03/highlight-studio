"""OpenAI-compatible LLM scene evaluation provider (GPT-4o-mini, Ollama, vLLM, etc.)."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.providers.base import LLMProvider, SceneEvaluationResult
from app.providers.llm_local import LocalLLMProvider

logger = logging.getLogger(__name__)


class OpenAICompatibleLLMProvider(LLMProvider):
    name = "openai-llm"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.fallback = LocalLLMProvider()

    def evaluate_scene(self, scene_payload: dict[str, Any]) -> SceneEvaluationResult:
        if not self.settings.openai_api_key:
            return self.fallback.evaluate_scene(scene_payload)

        prompt = (
            "You are a senior video editor scoring one scene for an AI Highlight Studio reel. "
            "Respond ONLY with valid JSON containing keys: "
            "scene_summary, speech_summary, main_subject, important_action, "
            "content_importance_score, visual_interest_score, speech_importance_score, "
            "engagement_score, story_relevance_score, audio_quality_score (all 0-100 numbers), "
            "selection_reason (str), keywords (list[str]).\n\n"
            f"Scene data:\n{json.dumps(scene_payload, ensure_ascii=False)[:3000]}"
        )
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_llm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 800,
        }
        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                raw = str(resp.json()["choices"][0]["message"]["content"] or "").strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            p = json.loads(m.group(0) if m else raw)

            def _clamp(val: Any, default: float = 50.0) -> float:
                try:
                    return round(max(0.0, min(100.0, float(val))), 2)
                except (TypeError, ValueError):
                    return default

            return SceneEvaluationResult(
                scene_summary=str(p.get("scene_summary") or ""),
                speech_summary=str(p.get("speech_summary") or ""),
                main_subject=str(p.get("main_subject") or scene_payload.get("main_subject", "Scene"))[:255],
                important_action=str(p.get("important_action") or scene_payload.get("important_action", ""))[:500],
                content_importance_score=_clamp(p.get("content_importance_score")),
                visual_interest_score=_clamp(p.get("visual_interest_score")),
                speech_importance_score=_clamp(p.get("speech_importance_score")),
                engagement_score=_clamp(p.get("engagement_score")),
                story_relevance_score=_clamp(p.get("story_relevance_score")),
                audio_quality_score=_clamp(p.get("audio_quality_score")),
                selection_reason=str(p.get("selection_reason") or "Evaluated by configured LLM."),
                keywords=[str(k)[:40] for k in (p.get("keywords") or [])][:10],
                provider_meta={"provider": self.name, "model": self.settings.openai_llm_model},
            )
        except Exception as exc:
            logger.warning("OpenAI LLM evaluation failed (%s); falling back to local evaluator", exc)
            return self.fallback.evaluate_scene(scene_payload)
