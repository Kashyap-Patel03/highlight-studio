"""Tests for automatic source artifact cleanup and full export wipeout."""
from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.models.export import ExportFile
from app.models.user import User
from app.models.video import Video
from app.services.storage_cleanup_service import StorageCleanupService


def test_cleanup_source_then_delete_export(db_session):
    settings = get_settings()
    user = db_session.query(User).first()
    if not user:
        user = User(email="clean@test.dev", full_name="Clean", password_hash="x")
        db_session.add(user)
        db_session.commit()

    src = settings.uploads_dir / "cleanup_src.mp4"
    wav = settings.audio_dir / "cleanup_src.wav"
    poster = settings.thumbnails_dir / "cleanup_poster.jpg"
    tr_json = settings.transcripts_dir / "cleanup_vid.json"
    exp_file = settings.exports_dir / "cleanup_out.mp4"

    for p in (src, wav, poster, tr_json, exp_file):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 2048)

    video = Video(
        id="cleanup_vid",
        user_id=user.id,
        title="Cleanup Test",
        original_filename="cleanup_src.mp4",
        stored_path=str(src),
        audio_path=str(wav),
        poster_path=str(poster),
        rights_confirmed=True,
    )
    db_session.add(video)
    db_session.flush()

    thumb_dir = settings.thumbnails_dir / video.id
    thumb_dir.mkdir(parents=True, exist_ok=True)
    (thumb_dir / "scene_0000_thumb.jpg").write_bytes(b"t" * 512)

    exp = ExportFile(
        video_id=video.id,
        variant="best_600s",
        filename="cleanup_out.mp4",
        file_path=str(exp_file),
        expected_duration_seconds=600.0,
        status="completed",
    )
    db_session.add(exp)
    db_session.commit()

    svc = StorageCleanupService()
    res1 = svc.cleanup_source_artifacts(db_session, video)
    assert res1["deleted_items"] >= 4
    assert not src.exists()
    assert not wav.exists()
    assert not poster.exists()
    assert not tr_json.exists()
    assert not thumb_dir.exists()
    # Rendered export stays available for preview/download!
    assert exp_file.exists()

    # Now wipe export + DB records completely
    svc.delete_export_and_data(db_session, exp)
    assert not exp_file.exists()
    assert db_session.query(ExportFile).filter(ExportFile.id == exp.id).first() is None
    assert db_session.query(Video).filter(Video.id == video.id).first() is None
