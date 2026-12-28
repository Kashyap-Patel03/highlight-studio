"""Tests for copyright-safe YouTube & direct HTTPS URL import."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.services.video_url_import_service import (
    VideoUrlImportService,
    is_youtube_url,
    validate_public_http_url,
)


def test_youtube_url_detection():
    assert is_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is True
    assert is_youtube_url("https://youtu.be/dQw4w9WgXcQ") is True
    assert is_youtube_url("https://m.youtube.com/shorts/abc123") is True
    assert is_youtube_url("https://cdn.example.com/myvideo.mp4") is False


def test_ssrf_blocks_localhost_and_non_http():
    with pytest.raises(HTTPException) as exc1:
        validate_public_http_url("http://127.0.0.1:8000/video.mp4")
    assert exc1.value.status_code == 400

    with pytest.raises(HTTPException) as exc2:
        validate_public_http_url("file:///etc/passwd")
    assert exc2.value.status_code == 400


def test_import_url_requires_rights_confirmation(client):
    resp = client.post(
        "/api/videos/import-url",
        json={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "category": "general",
            "rights_confirmed": False,
        },
    )
    assert resp.status_code == 400
    assert "permission" in resp.json()["detail"].lower()


def test_import_url_rejects_private_ip(client):
    resp = client.post(
        "/api/videos/import-url",
        json={
            "url": "http://localhost:9000/secret.mp4",
            "rights_confirmed": True,
        },
    )
    assert resp.status_code == 400


def test_import_url_success_mocked_download(client, sample_video_path: Path):
    import shutil

    def _fake_download(self, _url: str, video_id: str):
        dest = self.settings.uploads_dir / f"{video_id}_mocked.mp4"
        shutil.copy2(sample_video_path, dest)
        return dest, "Authorized Mock Import", "mocked.mp4"

    with patch("app.services.video_url_import_service.validate_public_http_url", return_value="https://www.youtube.com/watch?v=abc123"), \
         patch.object(VideoUrlImportService, "_download_youtube", _fake_download):
        resp = client.post(
            "/api/videos/import-url",
            json={
                "url": "https://www.youtube.com/watch?v=abc123",
                "category": "educational",
                "rights_confirmed": True,
                "auto_analyze": False,
            },
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Authorized Mock Import"
    assert data["rights_confirmed"] is True
    assert data["category"] == "educational"
    assert data["duration_seconds"] > 8.0
