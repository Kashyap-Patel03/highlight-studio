"""Tests for static 2-line Hindi headline generation and crisp PNG banner rendering."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.services.hindi_banner_service import HindiBannerService


def test_generate_two_line_hindi_headline_offline(monkeypatch):
    svc = HindiBannerService()
    monkeypatch.setattr(svc.settings, "llm_provider", "local")
    l1, l2 = svc.generate_two_line_headline(
        video_title="Factory Tour 2026",
        category="factory_tour",
        scene_summaries=["Robot assembly line", "Quality check"],
        transcript_text="",
    )
    assert l1 and l2
    # Line 1 is Hindi Devanagari; Line 2 uses the actual video title when no Hindi transcript is present
    assert any("\u0900" <= ch <= "\u097F" for ch in l1)
    assert l2 == "Factory Tour 2026"


def test_generate_two_line_hindi_headline_respects_overrides():
    svc = HindiBannerService()
    l1, l2 = svc.generate_two_line_headline(
        video_title="Demo",
        category="general",
        scene_summaries=[],
        transcript_text="",
        override_line1="पहली मुख्य लाइन",
        override_line2="दूसरी मुख्य लाइन",
    )
    assert l1 == "पहली मुख्य लाइन"
    assert l2 == "दूसरी मुख्य लाइन"


def test_render_hindi_banner_png_creates_valid_image(tmp_path: Path):
    svc = HindiBannerService()
    out_png = tmp_path / "hindi_banner.png"
    path, h = svc.render_banner_png(
        out_path=out_png,
        video_width=1080,
        line1="इस वीडियो का सबसे खास पल!",
        line2="पूरी कहानी जानने के लिए अंत तक देखें",
        bg_color="#B19CD9",
    )
    assert path.exists()
    assert h >= 80
    with Image.open(path) as im:
        assert im.width == 1080
        assert im.height == h


def test_generate_social_bio_hindi_has_devanagari_and_hashtags(monkeypatch):
    svc = HindiBannerService()
    monkeypatch.setattr(svc.settings, "llm_provider", "local")
    bio = svc.generate_social_bio_hindi(
        video_title="Annual Robotics Summit Highlights",
        category="business",
        scene_summaries=["Keynote speech", "Panel discussion"],
        transcript_text="आज हम अपनी नई ऑटोमेशन मशीन का लाइव प्रदर्शन देखने जा रहे हैं। यह तकनीक समय और लागत दोनों बचाती है।",
        duration_seconds=600.0,
    )
    assert any("\u0900" <= ch <= "\u097F" for ch in bio)
    assert "10 मिनट" in bio
    assert "Annual Robotics Summit Highlights" in bio
    assert "ऑटोमेशन मशीन" in bio
    assert "#Robotics" in bio or "#Summit" in bio


def test_filters_out_whisper_garbage_and_repetition_loops(monkeypatch):
    from app.providers.stt_whisper import WhisperTranscriptionProvider

    bad = "بڑھberger &hd rainbow ஓtburn ஓtburn ஓtburn ஓtburn نہیں"
    assert WhisperTranscriptionProvider._is_hallucinated(bad, "hi") is True
    assert WhisperTranscriptionProvider._is_hallucinated("आज हम फैक्ट्री टूर कर रहे हैं।", "hi") is False

    svc = HindiBannerService()
    monkeypatch.setattr(svc.settings, "llm_provider", "local")
    bio = svc.generate_social_bio_hindi(
        video_title="My Own Demo Video",
        category="educational",
        scene_summaries=[],
        transcript_text=bad,
        duration_seconds=600.0,
    )
    assert "ஓtburn" not in bio
    assert "بڑھberger" not in bio
    assert "My Own Demo Video" in bio


def test_pick_best_dialogue_and_render_yellow_bar(tmp_path: Path, monkeypatch):
    svc = HindiBannerService()
    monkeypatch.setattr(svc.settings, "llm_provider", "local")
    segs = [
        "ठीक है",
        "बڑھberger ஓtburn ஓtburn ஓtburn نہیں",
        "अरे सुनो, आज का यह प्रदर्शन सच में कमाल का होने वाला है!",
        "हम यहाँ पर खड़े हैं",
    ]
    picked = svc.pick_best_dialogue_line(segs)
    assert picked is not None
    assert "कमाल का होने वाला है" in picked

    out_png = tmp_path / "dialogue_bar.png"
    path, h = svc.render_dialogue_bar_png(out_png, 1080, picked, bg_color="#F7E017")
    assert path.exists()
    assert h >= 60
