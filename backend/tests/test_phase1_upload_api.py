"""Phase 1 tests: health, auth, dashboard, video upload, format/rights/corruption validation."""
from __future__ import annotations

from pathlib import Path


def test_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["database_ok"] is True
    assert data["ffmpeg"]["ffmpeg_available"] is True
    assert data["limits"]["short_highlight_seconds"] == 300
    assert data["limits"]["extended_highlight_seconds"] == 600


def test_auth_register_and_login(client):
    reg = client.post(
        "/api/auth/register",
        json={"email": "editor@test.dev", "full_name": "Test Editor", "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    assert token

    login = client.post(
        "/api/auth/login",
        json={"email": "editor@test.dev", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "editor@test.dev"


def test_upload_requires_rights_confirmation(client, sample_video_path: Path):
    with sample_video_path.open("rb") as fh:
        resp = client.post(
            "/api/videos/upload",
            files={"file": ("demo.mp4", fh, "video/mp4")},
            data={"title": "Demo", "category": "manufacturing", "rights_confirmed": "false"},
        )
    assert resp.status_code == 400
    assert "permission" in resp.json()["detail"].lower()


def test_upload_rejects_unsupported_extension(client):
    resp = client.post(
        "/api/videos/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"rights_confirmed": "true"},
    )
    assert resp.status_code == 400
    assert "unsupported" in resp.json()["detail"].lower()


def test_upload_rejects_corrupted_file(client, corrupted_video_path: Path):
    with corrupted_video_path.open("rb") as fh:
        resp = client.post(
            "/api/videos/upload",
            files={"file": ("broken.mp4", fh, "video/mp4")},
            data={"rights_confirmed": "true"},
        )
    assert resp.status_code == 400
    assert "corrupted" in resp.json()["detail"].lower() or "invalid" in resp.json()["detail"].lower()


def test_upload_valid_video_and_dashboard_stats(client, sample_video_path: Path):
    with sample_video_path.open("rb") as fh:
        resp = client.post(
            "/api/videos/upload",
            files={"file": ("factory_tour.mp4", fh, "video/mp4")},
            data={"title": "Factory Tour Sample", "category": "factory_tour", "rights_confirmed": "true"},
        )
    assert resp.status_code == 201
    vid = resp.json()
    assert vid["title"] == "Factory Tour Sample"
    assert vid["width"] == 640
    assert vid["height"] == 360
    assert 8.0 <= vid["duration_seconds"] <= 10.5
    assert vid["has_audio"] is True
    assert vid["rights_confirmed"] is True

    # GET detail
    detail = client.get(f"/api/videos/{vid['id']}")
    assert detail.status_code == 200
    assert detail.json()["file_hash_sha256"]

    # Stream range request
    stream = client.get(f"/api/videos/{vid['id']}/stream", headers={"Range": "bytes=0-1023"})
    assert stream.status_code == 206
    assert len(stream.content) == 1024

    # Dashboard stats
    stats = client.get("/api/dashboard/stats")
    assert stats.status_code == 200
    assert stats.json()["total_uploaded"] >= 1
