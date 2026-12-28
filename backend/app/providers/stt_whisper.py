"""Whisper speech transcription provider (faster-whisper, openai-whisper, OpenAI API, or graceful fallback)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import httpx

from app.core.config import get_settings
from app.providers.base import TranscriptionProvider, TranscriptSegmentData

logger = logging.getLogger(__name__)


class WhisperTranscriptionProvider(TranscriptionProvider):
    name = "whisper"

    def __init__(self) -> None:
        self.settings = get_settings()

    def transcribe(
        self, audio_path: Path, language: Optional[str] = None
    ) -> list[TranscriptSegmentData]:
        if not audio_path.exists():
            return []

        provider = self.settings.stt_provider.lower()
        if provider == "disabled":
            return []

        if provider == "openai" and self.settings.openai_api_key and "PASTE_YOUR_" not in self.settings.openai_api_key:
            try:
                return self._transcribe_openai_api(audio_path, language)
            except Exception as exc:
                logger.warning("OpenAI/Groq Whisper API failed (%s); trying local Whisper", exc)

        # Try faster-whisper first (lowest RAM, fast CPU int8)
        try:
            return self._transcribe_faster_whisper(audio_path, language)
        except ImportError:
            pass
        except Exception as exc:
            logger.warning("faster-whisper failed (%s); trying openai-whisper", exc)

        # Try openai-whisper package
        try:
            return self._transcribe_openai_whisper(audio_path, language)
        except ImportError:
            pass
        except Exception as exc:
            logger.warning("openai-whisper failed (%s)", exc)

        logger.info(
            "No local Whisper runtime installed; returning empty transcript "
            "(install faster-whisper from requirements-ai.txt or configure OPENAI_API_KEY)."
        )
        return []

    def _transcribe_faster_whisper(
        self, audio_path: Path, language: Optional[str]
    ) -> list[TranscriptSegmentData]:
        import os
        from faster_whisper import WhisperModel  # type: ignore

        # Keep model cache inside workspace storage on D: so system drive stays free
        cache_dir = self.settings.storage_path.parent / ".cache" / "whisper"
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(cache_dir))

        model = WhisperModel(
            self.settings.whisper_model_size,
            device=self.settings.whisper_device,
            compute_type=self.settings.whisper_compute_type,
            download_root=str(cache_dir),
            cpu_threads=max(1, os.cpu_count() or 4),
        )
        target_lang = (language or self.settings.whisper_language or "").strip() or None
        task = (self.settings.whisper_task or "translate").strip().lower()
        if task not in ("translate", "transcribe"):
            task = "translate"
        initial_prompt = (
            "यह स्पष्ट हिंदी भाषा का वीडियो है। देवनागरी में लिखें।"
            if (task == "transcribe" and target_lang == "hi")
            else None
        )

        segments_iter, info = model.transcribe(
            str(audio_path),
            language=target_lang,
            task=task,
            initial_prompt=initial_prompt,
            word_timestamps=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            beam_size=1,
            best_of=1,
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            repetition_penalty=1.15,
        )
        detected_lang = "en" if task == "translate" else (getattr(info, "language", None) or target_lang or "en")
        filter_lang = None if task == "translate" else target_lang
        results: list[TranscriptSegmentData] = []
        for idx, seg in enumerate(segments_iter):
            text = (seg.text or "").strip()
            if not text or self._is_hallucinated(text, filter_lang):
                continue
            words = [
                {
                    "word": w.word.strip(),
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "probability": round(float(getattr(w, "probability", 1.0)), 3),
                }
                for w in (getattr(seg, "words", None) or [])
                if w.word and w.word.strip()
            ]
            conf = round(float(max(0.0, min(1.0, 1.0 + (seg.avg_logprob or -0.3)))), 3)
            results.append(
                TranscriptSegmentData(
                    segment_index=idx,
                    start_time=round(float(seg.start), 3),
                    end_time=round(float(seg.end), 3),
                    text=text,
                    language=detected_lang,
                    confidence=conf,
                    words=words,
                )
            )
        return results

    @staticmethod
    def _is_hallucinated(text: str, target_lang: Optional[str]) -> bool:
        """Filter Whisper repetition loops and wrong-script noise when Hindi is requested."""
        tokens = text.split()
        if len(tokens) >= 4:
            # Reject segments where one token repeats 3+ times in a row (classic Whisper loop)
            run = 1
            for i in range(1, len(tokens)):
                if tokens[i].lower() == tokens[i - 1].lower():
                    run += 1
                    if run >= 3:
                        return True
                else:
                    run = 1
        if target_lang == "hi":
            # Reject segments dominated by Arabic/Urdu/Tamil/other non-Devanagari scripts
            letters = [ch for ch in text if ch.isalpha()]
            if not letters:
                return True
            deva = sum(1 for ch in letters if "\u0900" <= ch <= "\u097F")
            bad_script = sum(
                1 for ch in letters
                if ("\u0600" <= ch <= "\u06FF") or ("\u0B80" <= ch <= "\u0BFF") or ("\u0C00" <= ch <= "\u0C7F")
            )
            if bad_script > 0 or (deva / len(letters)) < 0.35:
                return True
        return False

    def _transcribe_openai_whisper(
        self, audio_path: Path, language: Optional[str]
    ) -> list[TranscriptSegmentData]:
        import whisper  # type: ignore

        model = whisper.load_model(self.settings.whisper_model_size)
        result = model.transcribe(str(audio_path), language=language, word_timestamps=True)
        detected_lang = str(result.get("language") or language or "en")
        results: list[TranscriptSegmentData] = []
        for idx, seg in enumerate(result.get("segments") or []):
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            words = [
                {
                    "word": str(w.get("word") or "").strip(),
                    "start": round(float(w.get("start", 0.0)), 3),
                    "end": round(float(w.get("end", 0.0)), 3),
                    "probability": round(float(w.get("probability", 1.0)), 3),
                }
                for w in (seg.get("words") or [])
                if str(w.get("word") or "").strip()
            ]
            results.append(
                TranscriptSegmentData(
                    segment_index=idx,
                    start_time=round(float(seg.get("start", 0.0)), 3),
                    end_time=round(float(seg.get("end", 0.0)), 3),
                    text=text,
                    language=detected_lang,
                    confidence=0.85,
                    words=words,
                )
            )
        return results

    def _transcribe_openai_api(
        self, audio_path: Path, language: Optional[str]
    ) -> list[TranscriptSegmentData]:
        task = (self.settings.whisper_task or "translate").strip().lower()
        endpoint = "audio/translations" if task == "translate" else "audio/transcriptions"
        url = f"{self.settings.openai_base_url.rstrip('/')}/{endpoint}"
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key}"}
        target_lang = (language or self.settings.whisper_language or "").strip() or None
        data: dict[str, str] = {
            "model": self.settings.openai_whisper_model,
            "response_format": "verbose_json",
        }
        if task != "translate" and target_lang:
            data["language"] = target_lang
            if target_lang == "hi":
                data["prompt"] = "यह स्पष्ट हिंदी भाषा का वीडियो है। देवनागरी में लिखें।"

        with audio_path.open("rb") as fh:
            files = {"file": (audio_path.name, fh, "audio/wav")}
            with httpx.Client(timeout=300.0) as client:
                resp = client.post(url, headers=headers, data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()

        detected_lang = "en" if task == "translate" else str(payload.get("language") or target_lang or "hi")
        filter_lang = None if task == "translate" else target_lang
        results: list[TranscriptSegmentData] = []
        for idx, seg in enumerate(payload.get("segments") or []):
            text = str(seg.get("text") or "").strip()
            if not text or self._is_hallucinated(text, filter_lang):
                continue
            results.append(
                TranscriptSegmentData(
                    segment_index=idx,
                    start_time=round(float(seg.get("start", 0.0)), 3),
                    end_time=round(float(seg.get("end", 0.0)), 3),
                    text=text,
                    language=detected_lang,
                    confidence=0.9,
                )
            )
        return results
