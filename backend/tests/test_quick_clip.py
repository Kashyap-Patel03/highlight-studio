"""Tests for continuous best-clip selection and one-step quick-clip pipeline."""
from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import patch

from app.models.job import ProcessingJob
from app.models.scene import Scene, SceneAnalysis
from app.models.user import User
from app.models.video import Video
from app.services.highlight_selection_service import HighlightSelectionService
from app.services.video_url_import_service import VideoUrlImportService
from app.tasks.pipeline_tasks import run_quick_clip_pipeline


def test_select_best_continuous_3min_window(db_session):
    user = db_session.query(User).first()
    if not user:
        user = User(email="qc@test.dev", full_name="QC", password_hash="x")
        db_session.add(user)
        db_session.commit()

    # 10 scenes x 60s = 600s video; scenes 4, 5, 6 (240s–420s) have highest scores!
    video = Video(
        user_id=user.id,
        title="10-Min Continuous Test",
        original_filename="c.mp4",
        stored_path="/tmp/c.mp4",
        category="general",
        rights_confirmed=True,
        duration_seconds=600.0,
    )
    db_session.add(video)
    db_session.commit()

    scenes = []
    for i in range(10):
        s = Scene(video_id=video.id, scene_index=i, start_time=i * 60.0, end_time=(i + 1) * 60.0, duration=60.0)
        db_session.add(s)
        db_session.flush()
        score = 92.0 if i in (4, 5, 6) else 40.0
        db_session.add(
            SceneAnalysis(
                scene_id=s.id,
                main_subject=f"S{i}",
                scene_summary=f"Summary {i}",
                speech_summary="",
                content_importance_score=score,
                visual_interest_score=score,
                speech_importance_score=score,
                engagement_score=score,
                story_relevance_score=score,
                audio_quality_score=score,
                importance_score=score,
                repetition_risk=5.0,
                selection_reason=f"Peak moment {i}",
            )
        )
        scenes.append(s)
    db_session.commit()
    for s in scenes:
        db_session.refresh(s)

    hl = HighlightSelectionService().select_best_continuous_clip(
        db_session, video.id, scenes, 600.0, target_seconds=180, variant="3m"
    )
    assert len(hl.clips) == 1
    clip = hl.clips[0]
    assert abs(clip.start_time - 240.0) <= 0.5
    assert abs(clip.end_time - 420.0) <= 0.5
    assert abs(clip.duration - 180.0) <= 0.5
    assert clip.score_snapshot >= 90.0


def test_quick_clip_api_and_pipeline(client, db_session, sample_video_path: Path):
    def _fake_dl(self, _url: str, video_id: str):
        dest = self.settings.uploads_dir / f"{video_id}_qc.mp4"
        shutil.copy2(sample_video_path, dest)
        return dest, "Quick Clip Source", "qc.mp4"

    # Must reject without rights confirmation
    bad = client.post("/api/videos/quick-clip", json={"url": "https://www.youtube.com/watch?v=abc", "rights_confirmed": False})
    assert bad.status_code == 400

    with patch("app.services.video_url_import_service.validate_public_http_url", return_value="https://www.youtube.com/watch?v=abc"), \
         patch.object(VideoUrlImportService, "_download_youtube", _fake_dl), \
         patch("app.api.routes.videos.dispatch_quick_clip_job", return_value="sync-test"):
        resp = client.post(
            "/api/videos/quick-clip",
            json={
                "url": "https://www.youtube.com/watch?v=abc",
                "clip_duration_seconds": 180,
                "aspect_ratio": "original",
                "rights_confirmed": True,
            },
        )
    assert resp.status_code == 202
    data = resp.json()
    res = run_quick_clip_pipeline(data["job_id"], data["video_id"], clip_duration_seconds=180, aspect_ratio="9:16-fit")
    assert res["status"] == "completed"
    assert res["filename"] == "AI_Best_Clip_3_Minutes.mp4"
    assert res["validation_passed"] is True
    assert res["download_url"].startswith("/api/exports/")

    exp = client.get(f"/api/exports/{res['export_id']}").json()
    assert exp["height"] > exp["width"]  # Verified vertical 9:16 Reels canvas!

    dl = client.get(res["download_url"])
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "video/mp4"
    assert len(dl.content) > 4000
