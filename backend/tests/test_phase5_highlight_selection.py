"""Phase 5 tests: exact 300s (5m) & 600s (10m) highlight selection, expansion, and shortfall reporting."""
from __future__ import annotations

from app.models.scene import Scene, SceneAnalysis
from app.models.user import User
from app.models.video import Video
from app.services.highlight_selection_service import HighlightSelectionService


def _seed_video_with_scenes(db_session, scene_count: int, scene_duration: float, title: str):
    user = db_session.query(User).first()
    if not user:
        user = User(email="hl@test.dev", full_name="HL", password_hash="x")
        db_session.add(user)
        db_session.commit()

    total_dur = scene_count * scene_duration
    video = Video(
        user_id=user.id,
        title=title,
        original_filename="long.mp4",
        stored_path="/tmp/long.mp4",
        category="business",
        rights_confirmed=True,
        duration_seconds=total_dur,
    )
    db_session.add(video)
    db_session.commit()

    scenes = []
    for i in range(scene_count):
        s = Scene(
            video_id=video.id,
            scene_index=i,
            start_time=i * scene_duration,
            end_time=(i + 1) * scene_duration,
            duration=scene_duration,
        )
        db_session.add(s)
        db_session.flush()
        score = 50.0 + ((i * 17) % 45)
        rep = 80.0 if (i % 7 == 6) else 10.0
        db_session.add(
            SceneAnalysis(
                scene_id=s.id,
                main_subject=f"Subject {i}",
                scene_summary=f"Summary of scene {i}",
                speech_summary="",
                content_importance_score=score,
                visual_interest_score=score,
                speech_importance_score=score,
                engagement_score=score,
                story_relevance_score=score,
                audio_quality_score=score,
                importance_score=score,
                repetition_risk=rep,
                selection_reason=f"Key beat #{i}",
            )
        )
        scenes.append(s)
    db_session.commit()
    for s in scenes:
        db_session.refresh(s)
    return video, scenes


def test_exact_5m_and_10m_selection_from_35min_video(db_session):
    # 70 scenes x 30s = 2100s (35 minutes)
    video, scenes = _seed_video_with_scenes(db_session, 70, 30.0, "35-Min Keynote")
    hl_map = HighlightSelectionService().generate_both_highlights(
        db_session, video.id, scenes, [], video.duration_seconds
    )

    h5 = hl_map["5m"]
    h10 = hl_map["10m"]

    assert abs(h5.actual_duration_seconds - 300.0) <= 0.5
    assert abs(h10.actual_duration_seconds - 600.0) <= 0.5
    assert h5.status == "ready"
    assert h10.status == "ready"

    # Chronological order & no duplicate scenes
    starts5 = [c.start_time for c in h5.clips]
    assert starts5 == sorted(starts5)
    ids5 = {c.scene_id for c in h5.clips}
    ids10 = {c.scene_id for c in h10.clips}
    assert len(ids5) == len(h5.clips)
    assert len(ids10) == len(h10.clips)

    # 10-minute cut expands the 5-minute core with additional unique scenes
    assert ids5.issubset(ids10)
    assert len(ids10) > len(ids5)


def test_shortfall_warning_when_source_too_short(db_session):
    # 4 scenes x 20s = 80s total (insufficient for 300s/600s)
    video, scenes = _seed_video_with_scenes(db_session, 4, 20.0, "Short Clip")
    hl_map = HighlightSelectionService().generate_both_highlights(
        db_session, video.id, scenes, [], video.duration_seconds
    )
    h5 = hl_map["5m"]
    assert h5.status == "insufficient_source"
    assert h5.shortfall_warning is not None
    assert "insufficient" in h5.shortfall_warning.lower()
    # Must NOT duplicate footage to fake duration
    assert h5.actual_duration_seconds <= 80.1
