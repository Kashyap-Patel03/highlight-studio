"""AudioAssetService: manages copyright-safe licensed music & SFX and generates original built-in beds."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path

import numpy as np
import soundfile as sf
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audio_asset import AudioAsset

logger = logging.getLogger(__name__)


class AudioAssetService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def ensure_builtin_assets(self, db: Session) -> list[AudioAsset]:
        """Seed 100% original, mathematically synthesized CC0 ambient beds and transition SFX."""
        existing = db.query(AudioAsset).filter(AudioAsset.is_builtin.is_(True)).count()
        if existing >= 3:
            return db.query(AudioAsset).filter(AudioAsset.is_builtin.is_(True)).all()

        specs = [
            {
                "filename": "builtin_corporate_horizon.wav",
                "title": "Corporate Horizon (Original Synth Bed)",
                "asset_type": "music",
                "mood": "corporate",
                "duration": 30.0,
                "freqs": [220.0, 277.18, 329.63, 440.0],
            },
            {
                "filename": "builtin_cinematic_pulse.wav",
                "title": "Cinematic Pulse (Original Ambient Bed)",
                "asset_type": "music",
                "mood": "inspiring",
                "duration": 30.0,
                "freqs": [196.0, 246.94, 293.66, 392.0],
            },
            {
                "filename": "builtin_soft_whoosh.wav",
                "title": "Soft Transition Whoosh (Original SFX)",
                "asset_type": "sfx",
                "mood": "neutral",
                "duration": 0.9,
                "freqs": [],
            },
        ]

        created: list[AudioAsset] = []
        for spec in specs:
            already = db.query(AudioAsset).filter(AudioAsset.title == spec["title"]).first()
            if already:
                created.append(already)
                continue

            target_dir = (
                self.settings.assets_music_dir
                if spec["asset_type"] == "music"
                else self.settings.assets_sfx_dir
            )
            out_path = target_dir / spec["filename"]
            if not out_path.exists():
                if spec["asset_type"] == "music":
                    self._synthesize_ambient_bed(out_path, spec["duration"], spec["freqs"])
                else:
                    self._synthesize_soft_whoosh(out_path, spec["duration"])

            asset = AudioAsset(
                id=str(uuid.uuid4()),
                uploaded_by_user_id=None,
                title=spec["title"],
                asset_type=spec["asset_type"],
                mood=spec["mood"],
                artist_creator="AI Highlight Studio (Synthesized Original Audio)",
                file_path=str(out_path),
                duration_seconds=float(spec["duration"]),
                license_type="CC0-1.0 (Original Generated Work)",
                license_source="Built-in AI Highlight Studio Audio Synthesizer",
                license_url=None,
                attribution_text="No attribution required (original synthesized audio).",
                commercial_use_allowed=True,
                allowed_platforms=["youtube", "instagram", "linkedin", "tiktok", "website", "broadcast", "internal"],
                is_builtin=True,
            )
            db.add(asset)
            created.append(asset)

        db.commit()
        logger.info("Ensured %d built-in copyright-safe audio assets.", len(created))
        return created

    @staticmethod
    def _synthesize_ambient_bed(out_path: Path, duration: float, freqs: list[float], sr: int = 44100) -> None:
        t = np.linspace(0.0, duration, int(sr * duration), endpoint=False)
        signal = np.zeros_like(t)
        for i, f in enumerate(freqs):
            lfo = 0.65 + 0.35 * np.sin(2.0 * np.pi * (0.08 + 0.03 * i) * t + i)
            signal += lfo * (0.20 * np.sin(2.0 * np.pi * f * t) + 0.05 * np.sin(2.0 * np.pi * f * 2.0 * t))
        # Subtle warm bass pulse
        pulse = 0.5 + 0.5 * np.sin(2.0 * np.pi * 0.5 * t)
        signal += 0.10 * pulse * np.sin(2.0 * np.pi * (freqs[0] / 2.0) * t)

        # Smooth loop fades
        fade_len = int(sr * 1.2)
        signal[:fade_len] *= np.linspace(0.0, 1.0, fade_len)
        signal[-fade_len:] *= np.linspace(1.0, 0.0, fade_len)
        peak = float(np.max(np.abs(signal)) or 1.0)
        stereo = np.stack([signal / peak * 0.38, np.roll(signal, 240) / peak * 0.38], axis=1)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_path), stereo.astype(np.float32), sr)

    @staticmethod
    def _synthesize_soft_whoosh(out_path: Path, duration: float, sr: int = 44100) -> None:
        rng = np.random.default_rng(42)
        n = int(sr * duration)
        noise = rng.normal(0.0, 1.0, n)
        # Moving-average smoothing for gentle filtered air whoosh
        kernel = np.ones(48) / 48.0
        filtered = np.convolve(noise, kernel, mode="same")
        env = np.sin(np.linspace(0.0, np.pi, n)) ** 2
        sig = filtered * env
        peak = float(np.max(np.abs(sig)) or 1.0)
        sig = (sig / peak * 0.35).astype(np.float32)
        stereo = np.stack([sig, sig], axis=1)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_path), stereo, sr)
