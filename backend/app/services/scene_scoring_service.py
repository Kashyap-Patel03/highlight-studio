"""SceneScoringService: computes weighted 0–100 importance scores and separate repetition risk."""
from __future__ import annotations

import re
from typing import Optional

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.scene import Scene, SceneAnalysis
from app.models.transcript import Transcript
from app.providers.base import LLMProvider, VisualSceneInsight
from app.providers.factory import get_llm_provider
from app.services.transcription_service import TranscriptionService


class SceneScoringService:
    def __init__(self, llm_provider: Optional[LLMProvider] = None):
        self.settings = get_settings()
        self.llm = llm_provider or get_llm_provider()

    def score_and_persist(
        self,
        db: Session,
        scenes: list[Scene],
        transcripts: list[Transcript],
        visual_insights: dict[str, VisualSceneInsight],
        video_duration: float,
        video_category: str,
    ) -> list[SceneAnalysis]:
        results: list[SceneAnalysis] = []
        prior_histograms: list[np.ndarray] = []
        prior_token_sets: list[set[str]] = []

        for scene in scenes:
            db.query(SceneAnalysis).filter(SceneAnalysis.scene_id == scene.id).delete()

            insight = visual_insights.get(scene.id)
            transcript_text = TranscriptionService.get_text_for_range(
                transcripts, scene.start_time, scene.end_time
            )
            payload = {
                "scene_index": scene.scene_index,
                "start_time": scene.start_time,
                "end_time": scene.end_time,
                "duration": scene.duration,
                "video_duration": video_duration,
                "category": video_category,
                "transcript_text": transcript_text,
                "avg_brightness": scene.avg_brightness,
                "avg_contrast": scene.avg_contrast,
                "avg_saturation": scene.avg_saturation,
                "avg_motion": scene.avg_motion,
                "blur_score": scene.blur_score,
                "face_count_avg": scene.face_count_avg,
                "audio_energy_db": scene.audio_energy_db,
                "silence_ratio": scene.silence_ratio,
                "onset_density": scene.onset_density,
                "main_subject": insight.main_subject if insight else "General scene",
                "important_action": insight.important_action if insight else "",
                "visual_description": insight.visual_description if insight else "",
                "visual_interest_hint": insight.visual_interest_hint if insight else 50.0,
                "visual_keywords": insight.keywords if insight else [],
            }
            eval_res = self.llm.evaluate_scene(payload)

            # Weighted composite score (25 / 20 / 20 / 15 / 10 / 10)
            s = self.settings
            importance = (
                s.weight_content_importance * eval_res.content_importance_score
                + s.weight_visual_interest * eval_res.visual_interest_score
                + s.weight_speech_importance * eval_res.speech_importance_score
                + s.weight_engagement * eval_res.engagement_score
                + s.weight_story_relevance * eval_res.story_relevance_score
                + s.weight_audio_quality * eval_res.audio_quality_score
            )
            importance = round(max(0.0, min(100.0, importance)), 2)

            # Separate repetition risk vs earlier scenes (visual cosine + text Jaccard)
            curr_hist = self._to_vec(scene.color_histogram)
            curr_tokens = self._tokenize(transcript_text)
            rep_risk = self._compute_repetition_risk(
                curr_hist, curr_tokens, prior_histograms, prior_token_sets
            )

            if curr_hist is not None:
                prior_histograms.append(curr_hist)
            if curr_tokens:
                prior_token_sets.append(curr_tokens)

            analysis = SceneAnalysis(
                scene_id=scene.id,
                main_subject=eval_res.main_subject[:255],
                important_action=eval_res.important_action[:500],
                scene_summary=eval_res.scene_summary,
                speech_summary=eval_res.speech_summary,
                category_tag=(insight.category_tag if insight else video_category)[:80],
                content_importance_score=eval_res.content_importance_score,
                visual_interest_score=eval_res.visual_interest_score,
                speech_importance_score=eval_res.speech_importance_score,
                engagement_score=eval_res.engagement_score,
                story_relevance_score=eval_res.story_relevance_score,
                audio_quality_score=eval_res.audio_quality_score,
                importance_score=importance,
                repetition_risk=round(rep_risk, 2),
                selection_reason=eval_res.selection_reason,
                keywords=eval_res.keywords,
                provider_meta={
                    "llm": eval_res.provider_meta,
                    "vlm": insight.provider_meta if insight else None,
                    "weights": {
                        "content_importance": s.weight_content_importance,
                        "visual_interest": s.weight_visual_interest,
                        "speech_importance": s.weight_speech_importance,
                        "engagement": s.weight_engagement,
                        "story_relevance": s.weight_story_relevance,
                        "audio_quality": s.weight_audio_quality,
                    },
                },
            )
            db.add(analysis)
            results.append(analysis)

        db.commit()
        return results

    @staticmethod
    def _to_vec(raw: Optional[list[float]]) -> Optional[np.ndarray]:
        if not raw:
            return None
        arr = np.asarray(raw, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm <= 1e-8:
            return None
        return arr / norm

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return {w.lower() for w in re.findall(r"[A-Za-z0-9]{4,}", text or "")}

    @staticmethod
    def _compute_repetition_risk(
        curr_hist: Optional[np.ndarray],
        curr_tokens: set[str],
        prior_hists: list[np.ndarray],
        prior_tokens: list[set[str]],
    ) -> float:
        max_vis_sim = 0.0
        if curr_hist is not None and prior_hists:
            # Compare against all prior histograms (most recent gets full weight)
            for h in prior_hists:
                if h.shape == curr_hist.shape:
                    sim = float(np.dot(curr_hist, h))
                    if sim > max_vis_sim:
                        max_vis_sim = sim

        max_txt_sim = 0.0
        if curr_tokens and prior_tokens:
            for pt in prior_tokens:
                union = len(curr_tokens | pt)
                if union > 0:
                    jacc = len(curr_tokens & pt) / union
                    if jacc > max_txt_sim:
                        max_txt_sim = jacc

        if curr_tokens:
            # Blend visual and spoken similarity when speech is present
            risk = (0.55 * max_vis_sim + 0.45 * max_txt_sim) * 100.0
        else:
            # Only visual similarity available; require high overlap to flag as repetition
            risk = max(0.0, (max_vis_sim - 0.55) / 0.45) * 90.0
        return max(0.0, min(100.0, risk))
