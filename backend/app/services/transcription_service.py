"""TranscriptionService: generates, persists, and aligns Whisper transcripts with scenes."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.transcript import Transcript
from app.providers.base import TranscriptionProvider, TranscriptSegmentData
from app.providers.factory import get_transcription_provider

logger = logging.getLogger(__name__)


class TranscriptionService:
    def __init__(self, provider: Optional[TranscriptionProvider] = None):
        self.settings = get_settings()
        self.provider = provider or get_transcription_provider()

    def transcribe_and_store(
        self,
        db: Session,
        video_id: str,
        audio_path: Optional[Path],
        language: Optional[str] = None,
    ) -> list[Transcript]:
        # Remove prior transcript rows on re-analysis
        db.query(Transcript).filter(Transcript.video_id == video_id).delete()
        db.flush()

        if audio_path is None or not audio_path.exists():
            db.commit()
            return []

        segments: list[TranscriptSegmentData] = self.provider.transcribe(audio_path, language=language)
        if not segments:
            db.commit()
            return []

        rows: list[Transcript] = []
        for seg in segments:
            row = Transcript(
                video_id=video_id,
                segment_index=seg.segment_index,
                start_time=seg.start_time,
                end_time=seg.end_time,
                text=seg.text,
                language=seg.language,
                confidence=seg.confidence,
                speaker_label=seg.speaker_label,
                words=seg.words or None,
            )
            db.add(row)
            rows.append(row)

        db.commit()

        # Save JSON snapshot for audit/debugging
        out_json = self.settings.transcripts_dir / f"{video_id}.json"
        try:
            payload = [
                {
                    "segment_index": r.segment_index,
                    "start_time": r.start_time,
                    "end_time": r.end_time,
                    "text": r.text,
                    "language": r.language,
                    "confidence": r.confidence,
                    "words": r.words or [],
                }
                for r in rows
            ]
            out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to write transcript snapshot for %s: %s", video_id, exc)

        return rows

    @staticmethod
    def get_text_for_range(transcripts: list[Transcript], start_time: float, end_time: float) -> str:
        parts = [
            t.text.strip()
            for t in transcripts
            if t.end_time > start_time and t.start_time < end_time and t.text.strip()
        ]
        return " ".join(parts)

    @staticmethod
    def snap_to_sentence_boundaries(
        start_time: float,
        end_time: float,
        transcripts: list[Transcript],
        min_bound: float = 0.0,
        max_bound: Optional[float] = None,
        max_pad: float = 2.0,
    ) -> tuple[float, float]:
        """Avoid cutting mid-sentence when overlapping transcript segments sit close to clip edges."""
        new_start = start_time
        new_end = end_time
        for seg in transcripts:
            if seg.start_time < start_time < seg.end_time:
                if (start_time - seg.start_time) <= max_pad:
                    new_start = max(min_bound, seg.start_time)
                elif (seg.end_time - start_time) <= max_pad and seg.end_time < end_time - 1.5:
                    new_start = seg.end_time
            if seg.start_time < end_time < seg.end_time:
                if (seg.end_time - end_time) <= max_pad:
                    new_end = seg.end_time if max_bound is None else min(max_bound, seg.end_time)
                elif (end_time - seg.start_time) <= max_pad and seg.start_time > new_start + 1.5:
                    new_end = seg.start_time
        if new_end <= new_start:
            return start_time, end_time
        return round(new_start, 3), round(new_end, 3)
