"""Phase 4 tests: visual analysis, weighted 0-100 scoring formula, and repetition risk."""
from __future__ import annotations

from app.models.scene import Scene
from app.models.transcript import Transcript
from app.models.user import User
from app.models.video import Video
from app.providers.vlm_local import LocalVLMProvider
from app.services.scene_scoring_service import SceneScoringService


def test_scene_scoring_formula_and_repetition_risk(db_session):
    user = db_session.query(User).first()
    if not user:
        user = User(email="score@test.dev", full_name="Scorer", password_hash="x")
        db_session.add(user)
        db_session.commit()

    video = Video(
        user_id=user.id,
        title="Scoring Test",
        original_filename="score.mp4",
        stored_path="/tmp/score.mp4",
        category="manufacturing",
        rights_confirmed=True,
        duration_seconds=90.0,
    )
    db_session.add(video)
    db_session.commit()

    # Scene 0 & Scene 1 have identical histogram -> Scene 1 must show high repetition risk
    same_hist = [0.25] * 32
    diff_hist = [0.0 if i < 16 else 0.35 for i in range(32)]
    s0 = Scene(video_id=video.id, scene_index=0, start_time=0.0, end_time=20.0, duration=20.0,
               avg_brightness=130.0, avg_contrast=55.0, avg_saturation=80.0, avg_motion=12.0,
               blur_score=180.0, face_count_avg=1.0, audio_energy_db=-18.0, silence_ratio=0.1,
               onset_density=2.0, color_histogram=same_hist)
    s1 = Scene(video_id=video.id, scene_index=1, start_time=20.0, end_time=40.0, duration=20.0,
               avg_brightness=130.0, avg_contrast=55.0, avg_saturation=80.0, avg_motion=12.0,
               blur_score=180.0, face_count_avg=1.0, audio_energy_db=-18.0, silence_ratio=0.1,
               onset_density=2.0, color_histogram=same_hist)
    s2 = Scene(video_id=video.id, scene_index=2, start_time=40.0, end_time=60.0, duration=20.0,
               avg_brightness=120.0, avg_contrast=48.0, avg_saturation=60.0, avg_motion=6.0,
               blur_score=150.0, face_count_avg=0.0, audio_energy_db=-20.0, silence_ratio=0.2,
               onset_density=1.0, color_histogram=diff_hist)
    db_session.add_all([s0, s1, s2])
    db_session.commit()

    transcripts = [
        Transcript(video_id=video.id, segment_index=0, start_time=1.0, end_time=18.0,
                   text="Welcome to our factory innovation launch showing key robotic assembly quality."),
        Transcript(video_id=video.id, segment_index=1, start_time=21.0, end_time=38.0,
                   text="Welcome to our factory innovation launch showing key robotic assembly quality."),
        Transcript(video_id=video.id, segment_index=2, start_time=42.0, end_time=58.0,
                   text="Now we move into the testing lab to validate safety performance."),
    ]
    vlm = LocalVLMProvider()
    insights = {
        s.id: vlm.analyze_scene_frames([], {"category": "manufacturing", "avg_brightness": s.avg_brightness,
                                            "avg_contrast": s.avg_contrast, "avg_saturation": s.avg_saturation,
                                            "avg_motion": s.avg_motion, "blur_score": s.blur_score,
                                            "face_count_avg": s.face_count_avg})
        for s in (s0, s1, s2)
    }

    analyses = SceneScoringService().score_and_persist(
        db_session, [s0, s1, s2], transcripts, insights, 90.0, "manufacturing"
    )
    assert len(analyses) == 3
    for a in analyses:
        expected = (
            0.25 * a.content_importance_score
            + 0.20 * a.visual_interest_score
            + 0.20 * a.speech_importance_score
            + 0.15 * a.engagement_score
            + 0.10 * a.story_relevance_score
            + 0.10 * a.audio_quality_score
        )
        assert abs(a.importance_score - expected) <= 0.1
        assert a.selection_reason

    assert analyses[0].repetition_risk == 0.0
    assert analyses[1].repetition_risk > 80.0
    assert analyses[2].repetition_risk < analyses[1].repetition_risk
