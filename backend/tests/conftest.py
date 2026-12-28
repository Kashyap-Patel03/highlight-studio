"""Shared pytest fixtures for AI Highlight Studio tests."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

# Configure isolated temporary test storage & SQLite database before importing app
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="aihs_pytest_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_ROOT / 'test.db').as_posix()}"
os.environ["STORAGE_ROOT"] = str(_TMP_ROOT / "storage")
os.environ["TASK_RUNNER"] = "local"
os.environ["AUTH_REQUIRED"] = "false"
os.environ["SHORT_HIGHLIGHT_SECONDS"] = "300"
os.environ["EXTENDED_HIGHLIGHT_SECONDS"] = "600"
os.environ["MAX_VIDEO_DURATION_MINUTES"] = "40"
os.environ["MIN_SCENE_LENGTH_SECONDS"] = "1.5"
os.environ["MAX_SCENE_LENGTH_SECONDS"] = "15.0"

from app.core.config import get_settings

get_settings.cache_clear()

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.services.ffmpeg_utils import get_ffmpeg_binary


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def sample_video_path() -> Path:
    """Create a real 9-second multi-scene H.264/AAC test video using FFmpeg."""
    out = _TMP_ROOT / "sample_multiscene.mp4"
    ffmpeg = get_ffmpeg_binary()

    # 3 distinct visual scenes (blue/red/green) with audible sine tones so scene detection & audio work for real
    cmd = [
        ffmpeg, "-hide_banner", "-y",
        "-f", "lavfi", "-i", "color=c=0x1e3a8a:s=640x360:r=24:d=3",
        "-f", "lavfi", "-i", "color=c=0xb91c1c:s=640x360:r=24:d=3",
        "-f", "lavfi", "-i", "color=c=0x047857:s=640x360:r=24:d=3",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=44100:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100:duration=3",
        "-filter_complex",
        "[0:v][3:a][1:v][4:a][2:v][5:a]concat=n=3:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(out),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert res.returncode == 0, f"Failed generating sample video: {res.stderr}"
    return out


@pytest.fixture(scope="session")
def corrupted_video_path() -> Path:
    p = _TMP_ROOT / "corrupted.mp4"
    p.write_bytes(b"NOT_A_REAL_VIDEO_FILE_BYTES_1234567890")
    return p


@pytest.fixture(scope="session")
def sample_wav_path() -> Path:
    p = _TMP_ROOT / "sample.wav"
    sr = 16000
    t = np.linspace(0, 4.0, sr * 4, endpoint=False)
    sig = 0.2 * np.sin(2 * np.pi * 440 * t)
    sig[sr * 2 : sr * 3] = 0.0  # 1 second silence
    sf.write(str(p), sig.astype(np.float32), sr)
    return p
