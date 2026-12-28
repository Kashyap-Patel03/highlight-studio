"""Provider factory resolving configured local or hosted AI backends."""
from __future__ import annotations

from app.core.config import get_settings
from app.providers.base import LLMProvider, TranscriptionProvider, VLMProvider
from app.providers.llm_local import LocalLLMProvider
from app.providers.llm_openai import OpenAICompatibleLLMProvider
from app.providers.stt_whisper import WhisperTranscriptionProvider
from app.providers.vlm_local import LocalVLMProvider
from app.providers.vlm_openai import OpenAICompatibleVLMProvider


def get_transcription_provider() -> TranscriptionProvider:
    return WhisperTranscriptionProvider()


def get_vlm_provider() -> VLMProvider:
    settings = get_settings()
    if settings.vlm_provider.lower() == "openai" and settings.openai_api_key:
        return OpenAICompatibleVLMProvider()
    return LocalVLMProvider()


def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    key = (settings.openai_api_key or "").strip()
    if settings.llm_provider.lower() == "openai" and key and "PASTE_YOUR_" not in key:
        return OpenAICompatibleLLMProvider()
    return LocalLLMProvider()
