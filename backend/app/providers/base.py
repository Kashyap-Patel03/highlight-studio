"""Abstract AI provider interfaces for transcription, vision-language understanding, and LLM scoring."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class TranscriptSegmentData:
    segment_index: int
    start_time: float
    end_time: float
    text: str
    language: str = "en"
    confidence: Optional[float] = None
    speaker_label: Optional[str] = None
    words: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class VisualSceneInsight:
    main_subject: str
    important_action: str
    visual_description: str
    visual_interest_hint: float  # 0-100
    category_tag: str = "general"
    keywords: list[str] = field(default_factory=list)
    provider_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SceneEvaluationResult:
    scene_summary: str
    speech_summary: str
    main_subject: str
    important_action: str
    content_importance_score: float
    visual_interest_score: float
    speech_importance_score: float
    engagement_score: float
    story_relevance_score: float
    audio_quality_score: float
    selection_reason: str
    keywords: list[str] = field(default_factory=list)
    provider_meta: dict[str, Any] = field(default_factory=dict)


class TranscriptionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def transcribe(
        self, audio_path: Path, language: Optional[str] = None
    ) -> list[TranscriptSegmentData]:
        """Transcribe audio file into timestamped segments."""


class VLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def analyze_scene_frames(
        self,
        frame_paths: list[Path],
        scene_context: dict[str, Any],
    ) -> VisualSceneInsight:
        """Analyze representative keyframes from a single scene."""


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def evaluate_scene(self, scene_payload: dict[str, Any]) -> SceneEvaluationResult:
        """Generate structured summary, component scores, and selection rationale."""
