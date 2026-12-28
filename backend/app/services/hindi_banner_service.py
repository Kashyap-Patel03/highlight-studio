"""HindiBannerService: generates a static 2-line Hindi headline and renders a crisp PNG banner."""
from __future__ import annotations

import base64
import html
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import httpx
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_FONT_CANDIDATES = [
    # Windows Devanagari fonts
    r"C:\Windows\Fonts\NirmalaB.ttf",
    r"C:\Windows\Fonts\Nirmala.ttf",
    r"C:\Windows\Fonts\Nirmala.ttc",
    r"C:\Windows\Fonts\mangalb.ttf",
    r"C:\Windows\Fonts\mangal.ttf",
    # Linux / Docker Devanagari fonts (fonts-noto-core / fonts-lohit-deva)
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
    # General fallbacks
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

_CATEGORY_HINDI_MAP = {
    "general": "इस वीडियो का सबसे खास पल!",
    "business": "बिज़नेस का सबसे महत्वपूर्ण हिस्सा!",
    "manufacturing": "मैन्युफैक्चरिंग की खास झलक!",
    "factory_tour": "फैक्ट्री टूर के सबसे बेहतरीन पल!",
    "events": "इस इवेंट के सबसे यादगार पल!",
    "travel": "सफर के सबसे खूबसूरत दृश्य!",
    "educational": "इस वीडियो की सबसे ज़रूरी जानकारी!",
    "interviews": "इंटरव्यू की सबसे बड़ी बात!",
    "personal": "इस वीडियो के सबसे खास पल!",
    "promotional": "देखिए इस वीडियो की मुख्य झलक!",
    "entertainment": "सबसे मज़ेदार और खास पल!",
}

_CATEGORY_LINE2_FALLBACK = {
    "general": "पूरी कहानी जानने के लिए अंत तक देखें",
    "business": "मुख्य निष्कर्ष और अहम जानकारी",
    "manufacturing": "प्रोसेस और क्वालिटी की पूरी झलक",
    "factory_tour": "मशीनरी और काम का पूरा अनुभव",
    "events": "खास पल एक साथ 10 मिनट में",
    "travel": "बेहतरीन जगहें और अनुभव एक साथ",
    "educational": "आसान भाषा में पूरा सार",
    "interviews": "सीधे संवाद के मुख्य अंश",
    "personal": "यादगार लम्हे एक ही वीडियो में",
    "promotional": "मुख्य हाइलाइट्स एक नज़र में",
    "entertainment": "अंत तक ज़रूर देखें ये शानदार क्लिप",
}

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def sanitize_hex_color(value: Optional[str], default: str = "#B19CD9") -> str:
    if value and _HEX_COLOR_RE.match(value.strip()):
        return value.strip().upper()
    return default


def find_hindi_font_path() -> Optional[str]:
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            return path
    return None


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    c = sanitize_hex_color(hex_color).lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


class HindiBannerService:
    """Generates and renders a static 2-line Hindi headline banner placed above the video."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def generate_two_line_headline(
        self,
        video_title: str,
        category: str,
        scene_summaries: list[str],
        transcript_text: str,
        override_line1: Optional[str] = None,
        override_line2: Optional[str] = None,
    ) -> tuple[str, str]:
        """Return exactly 2 short static Hindi headline lines for the video."""
        l1 = (override_line1 or "").strip()
        l2 = (override_line2 or "").strip()
        if l1 and l2:
            return l1[:72], l2[:72]

        # Try configured OpenAI-compatible LLM (OpenAI / Groq / Gemini) for natural Hindi headline
        key = (self.settings.openai_api_key or "").strip()
        if self.settings.llm_provider.lower() == "openai" and key and "PASTE_YOUR_" not in key:
            llm_lines = self._generate_with_llm(video_title, category, scene_summaries, transcript_text)
            if llm_lines:
                return (l1 or llm_lines[0])[:72], (l2 or llm_lines[1])[:72]

        # Deterministic offline extraction using actual video title & transcript (when available)
        cat_key = (category or "general").strip().lower()
        clean_title = re.sub(r"\s+", " ", (video_title or "").strip())
        clean_title = re.sub(r"\s*\|.*$", "", clean_title).strip()  # drop trailing channel tags

        # Prefer clean Devanagari Hindi sentences from the video transcript (skip noise/loops/wrong scripts)
        devanagari_sents = [
            s.strip()
            for s in re.split(r"[।.!?;\n]+", transcript_text or "")
            if self._is_clean_hindi_sentence(s.strip())
        ]

        if re.search(r"[\u0900-\u097F]", clean_title):
            default_l1 = clean_title[:56]
            default_l2 = (
                devanagari_sents[0][:56]
                if devanagari_sents
                else _CATEGORY_LINE2_FALLBACK.get(cat_key, _CATEGORY_LINE2_FALLBACK["general"])
            )
        elif devanagari_sents:
            default_l1 = devanagari_sents[0][:56]
            default_l2 = (
                devanagari_sents[1][:56]
                if len(devanagari_sents) > 1
                else _CATEGORY_LINE2_FALLBACK.get(cat_key, _CATEGORY_LINE2_FALLBACK["general"])
            )
        elif clean_title and clean_title.lower() not in ("imported video", "video", "untitled"):
            default_l1 = _CATEGORY_HINDI_MAP.get(cat_key, _CATEGORY_HINDI_MAP["general"])
            default_l2 = clean_title[:56]
        else:
            default_l1 = _CATEGORY_HINDI_MAP.get(cat_key, _CATEGORY_HINDI_MAP["general"])
            default_l2 = _CATEGORY_LINE2_FALLBACK.get(cat_key, _CATEGORY_LINE2_FALLBACK["general"])

        return (l1 or default_l1)[:72], (l2 or default_l2)[:72]

    def generate_social_bio_hindi(
        self,
        video_title: str,
        category: str,
        scene_summaries: list[str],
        transcript_text: str,
        line1: Optional[str] = None,
        line2: Optional[str] = None,
        duration_seconds: float = 600.0,
    ) -> str:
        """Generate a short, ready-to-copy Hindi bio/caption from the actual analyzed video."""
        key = (self.settings.openai_api_key or "").strip()
        if self.settings.llm_provider.lower() == "openai" and key and "PASTE_YOUR_" not in key:
            llm_bio = self._generate_bio_with_llm(video_title, category, scene_summaries, transcript_text, duration_seconds)
            if llm_bio:
                return llm_bio

        cat_key = (category or "general").strip().lower()
        clean_title = re.sub(r"\s+", " ", (video_title or "").strip())
        mins = max(1, int(round(duration_seconds / 60.0)))

        # Pull clean spoken sentences from transcript (filter out Whisper loops / wrong-script garbage)
        sents = [
            s.strip()
            for s in re.split(r"[।.!?;\n]+", transcript_text or "")
            if len(s.strip()) >= 14 and not self._has_garbage_or_repetition(s.strip())
        ]
        devanagari_sents = [s for s in sents if self._is_clean_hindi_sentence(s)]

        # Build content-grounded headline & excerpt
        if line1 and line2:
            head = f"{line1.strip()}"
            sub = f"{line2.strip()}"
        elif clean_title:
            head = f"🎬 {clean_title[:90]}"
            sub = (
                f'"{devanagari_sents[0][:120]}"'
                if devanagari_sents
                else (f'"{sents[0][:120]}"' if sents else _CATEGORY_LINE2_FALLBACK.get(cat_key, _CATEGORY_LINE2_FALLBACK["general"]))
            )
        else:
            head = _CATEGORY_HINDI_MAP.get(cat_key, _CATEGORY_HINDI_MAP["general"])
            sub = (
                f'"{devanagari_sents[0][:120]}"'
                if devanagari_sents
                else _CATEGORY_LINE2_FALLBACK.get(cat_key, _CATEGORY_LINE2_FALLBACK["general"])
            )

        # Avoid duplicating title if line1/line2 didn't include it
        title_line = ""
        if clean_title and clean_title[:25].lower() not in (head + " " + sub).lower():
            title_line = f"{clean_title[:90]}\n"

        # Dynamic topic hashtags derived from title + category
        base_tags_map = {
            "business": ["#Business", "#HindiVideo", "#Highlights"],
            "manufacturing": ["#Manufacturing", "#Engineering", "#HindiVideo"],
            "factory_tour": ["#FactoryTour", "#Manufacturing", "#HindiVideo"],
            "events": ["#Events", "#Celebration", "#Highlights"],
            "travel": ["#Travel", "#HindiVideo", "#Highlights"],
            "educational": ["#Education", "#Knowledge", "#HindiVideo"],
            "interviews": ["#Interview", "#Podcast", "#HindiVideo"],
            "personal": ["#Vlog", "#Memories", "#HindiVideo"],
            "promotional": ["#Showcase", "#Highlights", "#HindiVideo"],
            "entertainment": ["#Entertainment", "#HindiVideo", "#Highlights"],
        }
        tags = list(base_tags_map.get(cat_key, ["#Highlights", "#HindiVideo", "#Reels"]))
        stop = {"the", "and", "for", "with", "from", "this", "that", "full", "video", "episode", "official", "part", "new", "live", "2024", "2025", "2026"}
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", clean_title):
            low = tok.lower()
            if low in stop:
                continue
            ht = f"#{tok[:18]}"
            if ht.lower() not in {t.lower() for t in tags}:
                tags.append(ht)
            if len(tags) >= 6:
                break

        spoken_note = ""
        if devanagari_sents and devanagari_sents[0][:60] not in (head + " " + sub):
            spoken_note = f'\nमुख्य झलक: "{devanagari_sents[0][:110]}"'
        elif sents and not devanagari_sents and sents[0][:60] not in (head + " " + sub):
            spoken_note = f'\nमुख्य झलक: "{sents[0][:110]}"'

        return (
            f"{head}\n"
            f"{title_line}"
            f"{sub}{spoken_note}\n"
            f"इस {mins} मिनट के खास वीडियो को पूरा देखें, लाइक और शेयर करें।\n\n"
            f"{' '.join(tags)}"
        )

    @staticmethod
    def _has_garbage_or_repetition(text: str) -> bool:
        tokens = text.split()
        run = 1
        for i in range(1, len(tokens)):
            if tokens[i].lower() == tokens[i - 1].lower():
                run += 1
                if run >= 3:
                    return True
            else:
                run = 1
        # Reject wrong-script Urdu/Arabic/Tamil noise inside Hindi outputs
        if re.search(r"[\u0600-\u06FF\u0B80-\u0BFF\u0C00-\u0C7F]", text):
            return True
        return False

    @classmethod
    def _is_clean_hindi_sentence(cls, text: str) -> bool:
        if len(text) < 12 or cls._has_garbage_or_repetition(text):
            return False
        letters = [ch for ch in text if ch.isalpha()]
        if not letters:
            return False
        deva = sum(1 for ch in letters if "\u0900" <= ch <= "\u097F")
        return (deva / len(letters)) >= 0.5

    def pick_best_dialogue_line(
        self,
        transcript_segments: list[str],
        override_text: Optional[str] = None,
    ) -> Optional[str]:
        """Pick one punchy static Hindi dialogue line (uses LLM to translate/select when transcript is English)."""
        if override_text and override_text.strip():
            return override_text.strip()[:72]

        clean_all = [
            re.sub(r"\s+", " ", s).strip()
            for s in transcript_segments
            if s and len(s.strip()) >= 12 and not self._has_garbage_or_repetition(s.strip())
        ]
        # Prefer configured LLM so English-translated captions still produce a sharp Hindi main dialogue!
        key = (self.settings.openai_api_key or "").strip()
        if clean_all and self.settings.llm_provider.lower() == "openai" and key and "PASTE_YOUR_" not in key:
            llm_quote = self._pick_dialogue_with_llm(clean_all)
            if llm_quote:
                return llm_quote[:72]

        candidates: list[tuple[float, str]] = []
        punch_words = {
            "क्यों", "क्या", "कैसे", "अरे", "सच", "देखो", "सुनो", "बड़ी", "खास", "पहली",
            "आखिर", "जरूर", "ज़रूर", "कमाल", "गजब", "ग़ज़ब", "पता", "खेल", "ध्यान", "रुको",
            "नहीं", "बिल्कुल", "हमेशा", "ज़िंदगी", "जिंदगी", "जीत", "राज़", "राज",
        }
        for raw in clean_all:
            for part in re.split(r"[।\n]+", raw or ""):
                s = re.sub(r"\s+", " ", part).strip()
                if not self._is_clean_hindi_sentence(s):
                    continue
                if len(s) < 16 or len(s) > 78:
                    continue
                # Score ideal memorable quote length (~28-56 chars) + emotion/punctuation
                length_score = 40.0 - abs(len(s) - 42) * 0.7
                punct_bonus = 18.0 if any(ch in s for ch in ("!", "?")) else 0.0
                word_hits = sum(1 for w in s.split() if w.strip(".,!?") in punch_words)
                score = length_score + punct_bonus + min(24.0, word_hits * 8.0)
                candidates.append((score, s))

        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1][:72]

    def _pick_dialogue_with_llm(self, segments: list[str]) -> Optional[str]:
        sample = "\n".join(segments[:40])[:2200]
        prompt = (
            "From the video transcript below, pick the SINGLE most catchy, memorable, or important spoken dialogue "
            "and write it as ONE short line in natural Hindi (Devanagari script only, max 9 words, no emojis, "
            "no quotes, no invented facts). This single Hindi line stays fixed at the bottom of the whole video.\n"
            "Respond ONLY with valid JSON: {\"dialogue\": \"...\"}.\n\n"
            f"Transcript:\n{sample}"
        )
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key.strip()}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_llm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 500,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                raw = str(resp.json()["choices"][0]["message"]["content"] or "").strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            parsed = json.loads(m.group(0) if m else raw)
            quote = str(parsed.get("dialogue") or "").strip().strip('"').strip("'")
            if quote and any("\u0900" <= ch <= "\u097F" for ch in quote):
                return quote[:72]
        except Exception as exc:
            logger.warning("LLM Hindi main dialogue extraction failed (%s)", exc)
        return None

    def render_dialogue_bar_png(
        self,
        out_path: Path,
        video_width: int,
        dialogue_text: str,
        bg_color: str = "#F7E017",
        text_color: str = "#0F172A",
        max_bar_height: Optional[int] = None,
    ) -> tuple[Path, int]:
        """Render a crisp static single-line yellow dialogue bar PNG for below the video."""
        clean = (dialogue_text or "").strip()[:76]
        if not clean:
            raise ValueError("Dialogue text is required.")

        width = max(320, int(video_width))
        max_h = max_bar_height or max(72, int(width * 0.13))
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if os.name == "nt" and self._render_with_wpf_shaping(
            out_path=out_path,
            width=width,
            lines=[clean],
            bg_color=bg_color,
            text_color=text_color,
            stroke_color=bg_color,  # clean bold dark text on yellow strip without ugly halo
            max_banner_height=max_h,
            border_top=True,
            stroke_scale=0.0,
        ):
            with Image.open(out_path) as check_im:
                return out_path, check_im.height

        # Fallback: headless Chromium on Linux/Docker (for crisp Devanagari shaping!)
        if os.name != "nt" and self._render_with_browser_shaping(
            out_path=out_path,
            width=width,
            lines=[clean],
            bg_color=bg_color,
            text_color=text_color,
            stroke_color=bg_color,
            max_banner_height=max_h,
        ):
            with Image.open(out_path) as check_im:
                return out_path, check_im.height

        # Final fallback: Pillow
        return self.render_banner_png(
            out_path=out_path,
            video_width=width,
            line1=clean,
            line2="",
            bg_color=bg_color,
            text_color=text_color,
            stroke_color=bg_color,
            max_banner_height=max_h,
        )

    def _generate_bio_with_llm(
        self,
        video_title: str,
        category: str,
        scene_summaries: list[str],
        transcript_text: str,
        duration_seconds: float,
    ) -> Optional[str]:
        mins = max(1, int(round(duration_seconds / 60.0)))
        prompt = (
            "Write a short, engaging, factual social-media upload caption/bio in Hindi (Devanagari script) "
            f"for a {mins}-minute video highlight. Keep it 2 short sentences plus 4-5 relevant hashtags on the last line. "
            "Do not invent facts. Respond ONLY with the plain caption text.\n\n"
            f"Title: {video_title}\n"
            f"Category: {category}\n"
            f"Top scenes: {' | '.join(scene_summaries[:6])[:800]}\n"
            f"Transcript sample: {transcript_text[:900]}"
        )
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_llm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
            "max_tokens": 700,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                text = str(resp.json()["choices"][0]["message"]["content"] or "").strip()
            if text:
                return text[:600]
        except Exception as exc:
            logger.warning("LLM Hindi bio generation failed (%s); using local Hindi fallback", exc)
        return None

    def _generate_with_llm(
        self,
        video_title: str,
        category: str,
        scene_summaries: list[str],
        transcript_text: str,
    ) -> Optional[tuple[str, str]]:
        prompt = (
            "Write EXACTLY 2 short, catchy, factual headline lines in Hindi (Devanagari script only, "
            "each line max 7 words, no emojis, no invented facts) summarizing this video for a static "
            "top banner that stays visible throughout the entire video. "
            "Respond ONLY with JSON: {\"line1\": \"...\", \"line2\": \"...\"}.\n\n"
            f"Title: {video_title}\n"
            f"Category: {category}\n"
            f"Top scenes: {' | '.join(scene_summaries[:6])[:800]}\n"
            f"Transcript sample: {transcript_text[:900]}"
        )
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.settings.openai_llm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 600,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                raw = str(resp.json()["choices"][0]["message"]["content"] or "").strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            parsed = json.loads(m.group(0) if m else raw)
            line1 = str(parsed.get("line1") or "").strip()
            line2 = str(parsed.get("line2") or "").strip()
            if line1 and line2:
                return line1[:72], line2[:72]
        except Exception as exc:
            logger.warning("LLM Hindi headline generation failed (%s); using local Hindi fallback", exc)
        return None

    def render_banner_png(
        self,
        out_path: Path,
        video_width: int,
        line1: str,
        line2: str,
        bg_color: str = "#B19CD9",
        text_color: str = "#FFFFFF",
        stroke_color: str = "#000000",
        max_banner_height: Optional[int] = None,
    ) -> tuple[Path, int]:
        """Render a static full-width banner PNG containing exactly 2 bold Hindi lines.

        Returns (png_path, banner_height_px).
        """
        width = max(320, int(video_width))
        lines = [ln.strip() for ln in (line1, line2) if ln and ln.strip()][:2]
        if not lines:
            raise ValueError("At least one headline line is required to render the banner.")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Prefer Windows WPF DirectWrite shaping first (fast, zero browser RAM, flawless Hindi matras)
        if os.name == "nt" and self._render_with_wpf_shaping(
            out_path, width, lines, bg_color, text_color, stroke_color, max_banner_height
        ):
            with Image.open(out_path) as check_im:
                return out_path, check_im.height

        # Fallback: headless Chromium/Edge on Linux/macOS (if installed)
        if os.name != "nt" and self._render_with_browser_shaping(
            out_path, width, lines, bg_color, text_color, stroke_color, max_banner_height
        ):
            with Image.open(out_path) as check_im:
                return out_path, check_im.height

        font_path = find_hindi_font_path()
        pad_x = max(18, int(width * 0.04))
        pad_y = max(14, int(width * 0.024))
        line_gap = max(8, int(width * 0.014))
        usable_w = width - 2 * pad_x

        # Choose largest bold font size that fits BOTH lines comfortably inside usable_w
        start_size = max(24, int(width * 0.072))
        min_size = 16
        probe_img = Image.new("RGBA", (width, 100), (0, 0, 0, 0))
        probe_draw = ImageDraw.Draw(probe_img)

        chosen_font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.load_default()
        chosen_size = start_size
        line_boxes: list[tuple[int, int, int, int]] = []
        stroke_w = max(2, int(round(start_size * 0.075)))

        for size in range(start_size, min_size - 1, -2):
            stroke_w = max(2, int(round(size * 0.075)))
            try:
                font = (
                    ImageFont.truetype(font_path, size=size)
                    if font_path
                    else ImageFont.load_default()
                )
            except Exception:
                font = ImageFont.load_default()

            boxes = [probe_draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
            max_w = max((b[2] - b[0]) for b in boxes)
            total_h = sum((b[3] - b[1]) for b in boxes) + line_gap * (len(lines) - 1) + 2 * pad_y

            chosen_font = font
            chosen_size = size
            line_boxes = boxes
            if max_w <= usable_w and (max_banner_height is None or total_h <= max_banner_height):
                break

        content_h = sum((b[3] - b[1]) for b in line_boxes) + line_gap * (len(lines) - 1)
        banner_h = content_h + 2 * pad_y
        if banner_h % 2 != 0:
            banner_h += 1

        img = Image.new("RGBA", (width, banner_h), _hex_to_rgba(bg_color, 255))
        draw = ImageDraw.Draw(img)

        # Subtle bottom accent border matching bold social-reel banner styling
        draw.rectangle([(0, banner_h - 4), (width, banner_h)], fill=(15, 23, 42, 220))

        fill_rgba = _hex_to_rgba(text_color, 255)
        stroke_rgba = _hex_to_rgba(stroke_color, 255)

        cur_y = pad_y
        for ln, box in zip(lines, line_boxes):
            tw = box[2] - box[0]
            th = box[3] - box[1]
            tx = (width - tw) // 2 - box[0]
            ty = cur_y - box[1]
            draw.text(
                (tx, ty),
                ln,
                font=chosen_font,
                fill=fill_rgba,
                stroke_width=stroke_w,
                stroke_fill=stroke_rgba,
            )
            cur_y += th + line_gap

        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path), format="PNG")
        logger.info(
            "Rendered static Hindi banner (%dx%d, font=%s @ %dpx)",
            width,
            banner_h,
            Path(font_path).name if font_path else "default",
            chosen_size,
        )
        return out_path, banner_h

    @staticmethod
    def _render_with_wpf_shaping(
        out_path: Path,
        width: int,
        lines: list[str],
        bg_color: str,
        text_color: str,
        stroke_color: str,
        max_banner_height: Optional[int],
        border_top: bool = False,
        stroke_scale: float = 0.16,
    ) -> bool:
        """Render crisp Devanagari Hindi banner via Windows WPF DirectWrite (stroke behind fill)."""
        safe_bg = sanitize_hex_color(bg_color)
        safe_fg = sanitize_hex_color(text_color, "#FFFFFF")
        safe_stroke = sanitize_hex_color(stroke_color, "#000000")

        b64_lines = [base64.b64encode(ln.encode("utf-8")).decode("ascii") for ln in lines[:2]]
        lines_ps = ",".join(f'"{b}"' for b in b64_lines)
        max_h = max_banner_height or int(width * 0.28)
        out_escaped = str(out_path.resolve()).replace("'", "''")

        ps_script = f"""
Add-Type -AssemblyName PresentationCore, PresentationFramework, WindowsBase
$w = {width}
$maxH = {max_h}
$padX = [Math]::Max(20, [int]($w * 0.03))
$padY = [Math]::Max(16, [int]($w * 0.02))
$gap = [Math]::Max(8, [int]($w * 0.01))
$usableW = $w - (2 * $padX)
$culture = [System.Globalization.CultureInfo]::GetCultureInfo("hi-IN")
$tf = New-Object System.Windows.Media.Typeface((New-Object System.Windows.Media.FontFamily("Nirmala UI")), [System.Windows.FontStyles]::Normal, [System.Windows.FontWeights]::ExtraBold, [System.Windows.FontStretches]::Normal)
$b64List = @({lines_ps})
$lines = @($b64List | ForEach-Object {{ [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($_)) }})

$chosenSize = [Math]::Max(22.0, [double]($w * 0.064))
$minSize = 18.0
$fts = @()
while ($chosenSize -ge $minSize) {{
  $fts = @()
  $overflow = $false
  $totalH = 0.0
  foreach ($ln in $lines) {{
    $ft = New-Object System.Windows.Media.FormattedText($ln, $culture, [System.Windows.FlowDirection]::LeftToRight, $tf, $chosenSize, [System.Windows.Media.Brushes]::White, 1.0)
    if ($ft.Width -gt $usableW) {{ $overflow = $true }}
    $fts += $ft
    $totalH += $ft.Height
  }}
  $totalH += $gap * ($lines.Count - 1) + (2 * $padY)
  if (-not $overflow -and $totalH -le $maxH) {{ break }}
  $chosenSize -= 2.0
}}

$h = [int][Math]::Ceiling(($fts | Measure-Object -Property Height -Sum).Sum + ($gap * ($lines.Count - 1)) + (2 * $padY))
if (($h % 2) -ne 0) {{ $h += 1 }}

$bgBrush = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.ColorConverter]::ConvertFromString("{safe_bg}"))
$fgBrush = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.ColorConverter]::ConvertFromString("{safe_fg}"))
$stBrush = New-Object System.Windows.Media.SolidColorBrush([System.Windows.Media.ColorConverter]::ConvertFromString("{safe_stroke}"))
$strokeWidth = if ({stroke_scale:.3f} -gt 0) {{ [Math]::Max(4.0, [Math]::Round($chosenSize * {stroke_scale:.3f}, 1)) }} else {{ 0.0 }}
$pen = if ($strokeWidth -gt 0) {{
  $p = New-Object System.Windows.Media.Pen($stBrush, $strokeWidth)
  $p.LineJoin = [System.Windows.Media.PenLineJoin]::Round
  $p
}} else {{ $null }}

$visual = New-Object System.Windows.Media.DrawingVisual
$dc = $visual.RenderOpen()
$dc.DrawRectangle($bgBrush, $null, (New-Object System.Windows.Rect(0, 0, $w, $h)))
if (${'true' if border_top else 'false'}) {{
  $dc.DrawRectangle([System.Windows.Media.Brushes]::Black, $null, (New-Object System.Windows.Rect(0, 0, $w, 4)))
}} else {{
  $dc.DrawRectangle([System.Windows.Media.Brushes]::Black, $null, (New-Object System.Windows.Rect(0, ($h - 4), $w, 4)))
}}

$curY = [double]$padY
foreach ($ft in $fts) {{
  $tx = ($w - $ft.Width) / 2.0
  $geom = $ft.BuildGeometry((New-Object System.Windows.Point($tx, $curY)))
  if ($pen -ne $null) {{
    $dc.DrawGeometry($null, $pen, $geom)
  }}
  $dc.DrawGeometry($fgBrush, $null, $geom)
  $curY += $ft.Height + $gap
}}
$dc.Close()

$rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap($w, $h, 96, 96, [System.Windows.Media.PixelFormats]::Pbgra32)
$rtb.Render($visual)
$enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($rtb))
$fs = [System.IO.File]::Create('{out_escaped}')
try {{ $enc.Save($fs) }} finally {{ $fs.Close() }}
"""
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", ps_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=25,
                check=False,
            )
            if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
                logger.info("Rendered Hindi banner via WPF DirectWrite (%s)", out_path.name)
                return True
            logger.warning("WPF Hindi banner failed (rc=%s): %s", proc.returncode, (proc.stderr or "")[-400:])
        except Exception as exc:
            logger.warning("WPF Hindi banner exception: %s", exc)
        return False

    @staticmethod
    def _find_headless_browser() -> Optional[str]:
        candidates = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            shutil.which("chromium"),
            shutil.which("google-chrome"),
            shutil.which("msedge"),
        ]
        for c in candidates:
            if c and Path(c).exists():
                return str(c)
        return None

    def _render_with_browser_shaping(
        self,
        out_path: Path,
        width: int,
        lines: list[str],
        bg_color: str,
        text_color: str,
        stroke_color: str,
        max_banner_height: Optional[int],
    ) -> bool:
        browser = self._find_headless_browser()
        if not browser:
            return False

        safe_bg = sanitize_hex_color(bg_color)
        safe_fg = sanitize_hex_color(text_color, "#FFFFFF")
        safe_stroke = sanitize_hex_color(stroke_color, "#000000")
        banner_h = min(max_banner_height or int(width * 0.28), max(110, int(width * 0.22)))
        if banner_h % 2 != 0:
            banner_h += 1

        max_len = max(len(ln) for ln in lines)
        font_px = max(24, min(int(width * 0.068), int((width * 1.48) / max(10, max_len))))
        stroke_px = max(3, int(round(font_px * 0.14)))

        html_lines = "".join(f"<div class='ln'>{html.escape(ln)}</div>" for ln in lines)
        doc = f"""<!doctype html>
<html lang="hi">
<head>
<meta charset="utf-8" />
<style>
  html, body {{
    margin: 0; padding: 0; width: {width}px; height: {banner_h}px;
    background: {safe_bg}; overflow: hidden;
  }}
  .banner {{
    width: {width}px; height: {banner_h}px; box-sizing: border-box;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: {max(6, int(banner_h * 0.07))}px;
    padding: 8px {max(16, int(width * 0.03))}px;
    background: {safe_bg};
    border-bottom: 4px solid rgba(15,23,42,0.85);
    font-family: 'Nirmala UI', 'Noto Sans Devanagari', 'Mangal', sans-serif;
    font-weight: 800;
  }}
  .ln {{
    font-size: {font_px}px;
    line-height: 1.18;
    color: {safe_fg};
    -webkit-text-stroke: {stroke_px}px {safe_stroke};
    paint-order: stroke fill;
    text-align: center;
    white-space: nowrap;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
</style>
</head>
<body><div class="banner">{html_lines}</div></body>
</html>"""

        tmp_dir = Path(tempfile.mkdtemp(prefix="aihs_banner_"))
        try:
            html_file = tmp_dir / "banner.html"
            html_file.write_text(doc, encoding="utf-8")
            raw_png = tmp_dir / "raw.png"
            user_data_dir = tmp_dir / "profile"
            user_data_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                "--no-sandbox",
                "--hide-scrollbars",
                f"--user-data-dir={user_data_dir}",
                f"--window-size={width},{banner_h}",
                f"--screenshot={raw_png}",
                html_file.as_uri(),
            ]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=18, check=False)
            if (proc.returncode != 0 or not raw_png.exists()) and not raw_png.exists():
                cmd[1] = "--headless"
                subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=18, check=False)
            if not raw_png.exists() or raw_png.stat().st_size == 0:
                return False

            with Image.open(raw_png) as im:
                cropped = im.convert("RGBA").crop((0, 0, width, min(banner_h, im.height)))
                cropped.save(str(out_path), format="PNG")
            logger.info("Rendered Hindi banner via headless browser shaping (%dx%d)", width, banner_h)
            return True
        except Exception as exc:
            logger.warning("Browser Hindi shaping failed (%s); falling back to Pillow", exc)
            return False
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
