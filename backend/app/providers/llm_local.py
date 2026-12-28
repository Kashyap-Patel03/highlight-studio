"""Local explainable LLM-style scene evaluator (zero paid API requirement)."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.providers.base import LLMProvider, SceneEvaluationResult

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "were", "will",
    "would", "could", "about", "there", "their", "what", "when", "where", "which",
    "your", "into", "just", "like", "then", "than", "also", "very", "more", "some",
    "been", "they", "them", "here", "make", "made", "know", "going", "well", "yeah",
}

_HIGH_SIGNAL_TERMS = {
    "important", "key", "result", "launch", "build", "machine", "process", "quality",
    "safety", "system", "team", "customer", "first", "final", "best", "reveal",
    "demonstration", "demo", "step", "how", "why", "feature", "innovation", "achieve",
    "celebrate", "welcome", "conclusion", "summary", "impact", "million", "percent",
    "design", "assembly", "factory", "line", "robot", "engine", "solution", "highlight",
}


class LocalLLMProvider(LLMProvider):
    """Deterministic multi-signal scene evaluator producing explainable 0–100 scores."""

    name = "local-heuristic-llm"

    def evaluate_scene(self, scene_payload: dict[str, Any]) -> SceneEvaluationResult:
        transcript = str(scene_payload.get("transcript_text") or "").strip()
        duration = max(0.5, float(scene_payload.get("duration") or 1.0))
        start_time = float(scene_payload.get("start_time") or 0.0)
        video_duration = max(1.0, float(scene_payload.get("video_duration") or 1.0))
        energy_db = float(scene_payload.get("audio_energy_db") or -45.0)
        silence_ratio = float(scene_payload.get("silence_ratio") or 0.5)
        onset_density = float(scene_payload.get("onset_density") or 0.0)
        visual_hint = float(scene_payload.get("visual_interest_hint") or 50.0)
        motion = float(scene_payload.get("avg_motion") or 0.0)
        faces = float(scene_payload.get("face_count_avg") or 0.0)
        blur = float(scene_payload.get("blur_score") or 60.0)
        main_subject = str(scene_payload.get("main_subject") or "General scene")
        important_action = str(scene_payload.get("important_action") or "Scene progression")
        visual_desc = str(scene_payload.get("visual_description") or "")

        # Extract meaningful keywords from transcript
        words = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", transcript)]
        meaningful = [w for w in words if w not in _STOPWORDS]
        top_words = [w for w, _ in Counter(meaningful).most_common(6)]
        signal_hits = sum(1 for w in meaningful if w in _HIGH_SIGNAL_TERMS)

        # Speech importance (0–100)
        word_rate = len(words) / duration  # words/sec
        if len(words) == 0:
            speech_score = max(15.0, min(65.0, 22.0 + onset_density * 7.5 + (1.0 - silence_ratio) * 25.0))
            speech_summary = "Primarily visual/ambient moment with minimal spoken dialogue."
        else:
            pace_score = max(0.0, 100.0 - abs(word_rate - 2.3) * 22.0)
            signal_score = min(100.0, signal_hits * 22.0 + 35.0)
            density_score = min(100.0, len(set(meaningful)) * 4.5 + 25.0)
            speech_score = 0.35 * pace_score + 0.40 * signal_score + 0.25 * density_score
            speech_summary = transcript[:260] + ("..." if len(transcript) > 260 else "")

        # Audio quality (0–100)
        # Ideal broadcast/dialogue RMS falls around -24 dB to -10 dB
        loudness_score = max(5.0, 100.0 - abs(energy_db - (-18.0)) * 2.4)
        silence_penalty = silence_ratio * 35.0
        audio_quality = max(10.0, min(98.0, loudness_score - silence_penalty + 10.0))

        # Engagement (0–100)
        engagement = (
            0.34 * visual_hint
            + 0.24 * min(100.0, onset_density * 18.0 + 25.0)
            + 0.22 * min(100.0, motion * 4.2 + 20.0)
            + 0.20 * (85.0 if faces >= 0.4 else 45.0)
        )
        engagement = max(10.0, min(98.0, engagement))

        # Story relevance based on arc position (opening hook, key middle beats, strong close)
        rel_pos = start_time / video_duration
        if rel_pos <= 0.10:
            arc_bonus = 82.0
            arc_label = "opening hook"
        elif rel_pos >= 0.88:
            arc_bonus = 80.0
            arc_label = "closing takeaway"
        elif 0.35 <= rel_pos <= 0.72:
            arc_bonus = 72.0
            arc_label = "core narrative"
        else:
            arc_bonus = 62.0
            arc_label = "supporting context"

        story_relevance = max(15.0, min(98.0, 0.55 * arc_bonus + 0.45 * speech_score))

        # Content importance (0–100)
        sharp_ok = min(100.0, (blur / 180.0) * 100.0)
        dur_sweet_spot = 85.0 if 5.0 <= duration <= 28.0 else 65.0
        content_importance = (
            0.35 * speech_score
            + 0.30 * visual_hint
            + 0.20 * sharp_ok
            + 0.15 * dur_sweet_spot
        )
        content_importance = max(10.0, min(98.0, content_importance))

        # Build clear human-readable rationale
        reasons: list[str] = []
        if signal_hits >= 1:
            reasons.append("high-value key information in dialogue")
        if visual_hint >= 68:
            reasons.append("strong visual composition and clarity")
        if faces >= 0.4:
            reasons.append("clear human presence / presenter engagement")
        if motion >= 10:
            reasons.append("dynamic on-screen action")
        if audio_quality >= 70:
            reasons.append("clean audio levels")
        if arc_label in ("opening hook", "closing takeaway"):
            reasons.append(f"strong {arc_label} placement")
        if not reasons:
            reasons.append("solid contextual scene supporting overall continuity")

        selection_reason = f"Selected for {'; '.join(reasons[:4])}."

        scene_summary = visual_desc
        if transcript and transcript[:80] not in scene_summary:
            scene_summary = f"{visual_desc} Key speech covers: {speech_summary[:140]}"

        combined_kw = list(dict.fromkeys([*(scene_payload.get("visual_keywords") or []), *top_words]))[:10]

        return SceneEvaluationResult(
            scene_summary=scene_summary.strip(),
            speech_summary=speech_summary,
            main_subject=main_subject,
            important_action=important_action,
            content_importance_score=round(content_importance, 2),
            visual_interest_score=round(visual_hint, 2),
            speech_importance_score=round(speech_score, 2),
            engagement_score=round(engagement, 2),
            story_relevance_score=round(story_relevance, 2),
            audio_quality_score=round(audio_quality, 2),
            selection_reason=selection_reason,
            keywords=combined_kw,
            provider_meta={"provider": self.name, "arc_label": arc_label, "signal_hits": signal_hits},
        )
