"""Phase 6 & End-to-End tests: full pipeline analyze -> manual edit -> render -> validate -> download."""
from __future__ import annotations

from pathlib import Path

from app.tasks.pipeline_tasks import run_analysis_pipeline, run_render_pipeline
from app.models.job import ProcessingJob


def test_end_to_end_upload_analyze_edit_render_download(client, db_session, sample_video_path: Path):
    # 1. Upload
    with sample_video_path.open("rb") as fh:
        up = client.post(
            "/api/videos/upload",
            files={"file": ("e2e_factory.mp4", fh, "video/mp4")},
            data={"title": "E2E Factory Video", "category": "factory_tour", "rights_confirmed": "true"},
        )
    assert up.status_code == 201
    video_id = up.json()["id"]

    # 2. Run analysis pipeline synchronously for deterministic test
    job = ProcessingJob(
        video_id=video_id,
        job_type="analyze",
        status="queued",
        current_stage="Queued",
        progress_percent=0.0,
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    result = run_analysis_pipeline(job.id, video_id)
    assert result["status"] == "completed"

    # 3. Verify scenes & highlights exist
    scenes_resp = client.get(f"/api/videos/{video_id}/scenes")
    assert scenes_resp.status_code == 200
    scenes = scenes_resp.json()
    assert len(scenes) >= 2
    assert scenes[0]["analysis"]["importance_score"] > 0

    hl_resp = client.get(f"/api/videos/{video_id}/highlights")
    assert hl_resp.status_code == 200
    hls = {h["variant"]: h for h in hl_resp.json()}
    assert "5m" in hls and "10m" in hls

    # 4. Manual timeline edit on 5m variant
    edit_payload = {
        "clips": [
            {
                "scene_id": scenes[0]["id"],
                "start_time": 0.0,
                "end_time": 2.5,
                "role": "opening",
                "transition_type": "none",
                "selection_reason": "Edited opening",
            },
            {
                "scene_id": scenes[-1]["id"],
                "start_time": scenes[-1]["start_time"],
                "end_time": min(scenes[-1]["end_time"], scenes[-1]["start_time"] + 2.5),
                "role": "ending",
                "transition_type": "fade",
                "selection_reason": "Edited ending",
            },
        ],
        "strict_duration": False,
    }
    upd = client.put(f"/api/videos/{video_id}/highlights/5m", json=edit_payload)
    assert upd.status_code == 200
    assert upd.json()["clips"][0]["is_user_modified"] is True

    # 5. Built-in copyright-safe audio asset check
    assets_resp = client.get("/api/assets/audio")
    assert assets_resp.status_code == 200
    assets = assets_resp.json()
    music_assets = [a for a in assets if a["asset_type"] == "music"]
    assert len(music_assets) >= 1

    # 6. Render 5m MP4 with color grading, transitions, and licensed background music
    render_job = ProcessingJob(
        video_id=video_id,
        job_type="render",
        status="queued",
        current_stage="Queued",
        progress_percent=0.0,
    )
    db_session.add(render_job)
    db_session.commit()
    db_session.refresh(render_job)

    editing = {
        "color_grading": True,
        "color_preset": "cinematic",
        "smooth_transitions": True,
        "transition_duration": 0.25,
        "intro_card": True,
        "outro_card": False,
        "animated_captions": False,
        "background_music": True,
        "audio_asset_id": music_assets[0]["id"],
        "music_volume": 0.15,
        "dialogue_enhancement": True,
        "audio_normalization": True,
        "aspect_ratio": "16:9",
        "resolution_height": 360,
        "crf": 26,
    }
    r_res = run_render_pipeline(render_job.id, video_id, ["5m"], editing)
    assert r_res["status"] == "completed"
    export_id = r_res["export_ids"][0]

    # 7. Verify validation, license manifest, and downloadable MP4 bytes
    exp_resp = client.get(f"/api/exports/{export_id}")
    assert exp_resp.status_code == 200
    exp = exp_resp.json()
    assert exp["filename"] == "AI_Highlight_5_Minutes.mp4"
    assert exp["validation_passed"] is True
    assert exp["license_manifest"]["background_music_enabled"] is True

    dl = client.get(f"/api/exports/{export_id}/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "video/mp4"
    assert len(dl.content) > 5000
