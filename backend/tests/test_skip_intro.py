"""Tests verifying that the first 60 seconds are skipped from every long video."""
from __future__ import annotations

from app.models.scene import Scene, SceneAnalysis
from app.models.user import User
from app.models.video import Video
from app.services.highlight_selection_service import HighlightSelectionService


def _make_video_with_scored_scenes(db_session, count: int, scene_len: float):
    user = db_session.query(User).first()
    if not user:
        user = User(email="skip@test.dev", full_name="Skip", password_hash="x")
        db_session.add(user)
        db_session.commit()

    video = Video(
        user_id=user.id,
        title="Intro Skip Test",
        original_filename="intro.mp4",
        stored_path="/tmp/intro.mp4",
        category="general",
        rights_confirmed=True,
        duration_seconds=count * scene_len,
    )
    db_session.add(video)
    db_session.commit()

    scenes = []
    for i in range(count):
        s = Scene(video_id=video.id, scene_index=i, start_time=i * scene_len, end_time=(i + 1) * scene_len, duration=scene_len)
        db_session.add(s)
        db_session.flush()
        # Give the very first 60s (scenes 0 and 1) the highest score (99) — must STILL be skipped!
        score = 99.0 if i < 2 else (80.0 if i % 2 == 0 else 65.0)
        db_session.add(
            SceneAnalysis(
                scene_id=s.id,
                main_subject=f"S{i}",
                scene_summary=f"Scene {i}",
                speech_summary="",
                content_importance_score=score,
                visual_interest_score=score,
                speech_importance_score=score,
                engagement_score=score,
                story_relevance_score=score,
                audio_quality_score=score,
                importance_score=score,
                repetition_risk=5.0,
                selection_reason=f"Moment {i}",
            )
        )
        scenes.append(s)
    db_session.commit()
    for s in scenes:
        db_session.refresh(s)
    return video, scenes


def test_skip_first_60s_in_continuous_clip(db_session):
    # 30 scenes x 30s = 900s (15 min)
    video, scenes = _make_video_with_scored_scenes(db_session, 30, 30.0)
    hl = HighlightSelectionService().select_best_continuous_clip(
        db_session,
        video.id,
        scenes,
        video.duration_seconds,
        target_seconds=600,
        variant="best_600s",
        skip_start_seconds=60.0,
        skip_end_seconds=60.0,
    )
    assert len(hl.clips) == 1
    assert hl.clips[0].start_time >= 60.0
    assert hl.clips[0].end_time <= 840.0  # Must skip final 60s outro/end-screen!
    assert abs(hl.clips[0].duration - 600.0) <= 0.5


def test_skip_first_60s_in_highlights(db_session):
    # 40 scenes x 30s = 1200s (20 min)
    video, scenes = _make_video_with_scored_scenes(db_session, 40, 30.0)
    hl_map = HighlightSelectionService().generate_both_highlights(
        db_session,
        video.id,
        scenes,
        [],
        video.duration_seconds,
        skip_start_seconds=60.0,
        skip_end_seconds=60.0,
    )
    for variant in ("5m", "10m"):
        hl = hl_map[variant]
        assert all(c.start_time >= 60.0 for c in hl.clips), f"{variant} included intro < 60s!"
        assert all(c.end_time <= 1140.0 for c in hl.clips), f"{variant} included outro > 1140s!"


def test_short_video_does_not_become_empty(db_session):
    # 3 scenes x 10s = 30s total (< 60s) -> safely keeps full footage
    video, scenes = _make_video_with_scored_scenes(db_session, 3, 10.0)
    hl = HighlightSelectionService().select_best_continuous_clip(
        db_session, video.id, scenes, video.duration_seconds, target_seconds=600, variant="short", skip_start_seconds=60.0
    )
    assert len(hl.clips) == 1
    assert hl.clips[0].start_time == 0.0
    assert abs(hl.clips[0].duration - 30.0) <= 0.5
