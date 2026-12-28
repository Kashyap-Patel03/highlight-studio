"""Orchestrated video analysis and highlight rendering tasks (Celery + local thread compatible)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.core.celery_app import celery_app
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.audio_asset import AudioAsset
from app.models.export import ExportFile
from app.models.highlight import Highlight
from app.models.job import ProcessingJob
from app.models.scene import Scene
from app.models.video import Video
from app.schemas.export import EditingSettings
from app.services.audio_processing_service import AudioProcessingService
from app.services.export_validation_service import ExportValidationService
from app.services.frame_extraction_service import FrameExtractionService
from app.services.highlight_selection_service import HighlightSelectionService
from app.services.scene_detection_service import SceneDetectionService
from app.services.scene_scoring_service import SceneScoringService
from app.services.transcription_service import TranscriptionService
from app.services.video_metadata_service import VideoMetadataService
from app.services.video_rendering_service import VideoRenderingService
from app.services.visual_analysis_service import VisualAnalysisService

logger = logging.getLogger(__name__)


def _update_job(
    db,
    job: ProcessingJob,
    stage: str,
    progress: float,
    message: str,
    status: str = "processing",
    metrics: Optional[dict] = None,
) -> None:
    job.status = status
    job.current_stage = stage
    job.progress_percent = round(max(0.0, min(100.0, progress)), 1)
    job.stage_message = message[:500]
    if metrics is not None:
        merged = dict(job.stage_metrics or {})
        merged.update(metrics)
        job.stage_metrics = merged
    if status == "processing" and job.started_at is None:
        job.started_at = datetime.now(timezone.utc)
    if status in ("completed", "failed"):
        job.completed_at = datetime.now(timezone.utc)
    db.commit()


def run_analysis_pipeline(
    job_id: str,
    video_id: str,
    fast_mode: bool = False,
    skip_transcription: bool = False,
) -> dict:
    """Execute complete end-to-end analysis pipeline on a video."""
    db = SessionLocal()
    settings = get_settings()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if not job or not video:
            return {"status": "missing"}

        job.attempt_count += 1
        video.status = "processing"
        video.error_message = None
        db.commit()

        source_path = Path(video.stored_path)

        # Stage 1: Validating & Metadata (0 -> 10%)
        _update_job(db, job, "Validating", 5.0, "Validating source file integrity and streams...")
        meta_svc = VideoMetadataService()
        meta = meta_svc.extract_metadata(source_path)
        video.duration_seconds = meta.duration_seconds
        video.width = meta.width
        video.height = meta.height
        video.fps = meta.fps
        video.video_codec = meta.video_codec
        video.audio_codec = meta.audio_codec
        video.bitrate_kbps = meta.bitrate_kbps
        video.has_audio = meta.has_audio
        db.commit()
        _update_job(
            db, job, "Validating", 10.0,
            f"Validated {meta.duration_seconds:.1f}s ({meta.width}x{meta.height} @ {meta.fps:.1f} fps)",
            metrics={"duration_seconds": meta.duration_seconds, "resolution": f"{meta.width}x{meta.height}"},
        )

        # Stage 2: Scene Detection (10 -> 32%)
        _update_job(db, job, "Scene Detection", 14.0, "Detecting scene boundaries across entire video...")
        scene_svc = SceneDetectionService()

        def _sd_cb(frac: float, msg: str) -> None:
            _update_job(db, job, "Scene Detection", 14.0 + frac * 18.0, msg)

        boundaries = scene_svc.detect_scenes(source_path, meta.duration_seconds, progress_cb=_sd_cb)

        # Clear prior scenes on re-analysis
        db.query(Scene).filter(Scene.video_id == video.id).delete()
        db.flush()

        # Frame & thumbnail extraction
        _update_job(db, job, "Scene Detection", 33.0, f"Extracting representative frames for {len(boundaries)} scenes...")
        frame_svc = FrameExtractionService(keyframes_per_scene=1 if fast_mode else None)

        def _fe_cb(frac: float, msg: str) -> None:
            _update_job(db, job, "Scene Detection", 33.0 + frac * 12.0, msg)

        visual_metrics_list = frame_svc.extract_for_scenes(
            source_path, video.id, boundaries, progress_cb=_fe_cb
        )
        vm_by_idx = {vm.scene_index: vm for vm in visual_metrics_list}

        scene_rows: list[Scene] = []
        for b in boundaries:
            vm = vm_by_idx.get(b.scene_index)
            row = Scene(
                video_id=video.id,
                scene_index=b.scene_index,
                start_time=b.start_time,
                end_time=b.end_time,
                duration=b.duration,
                thumbnail_path=vm.thumbnail_path if vm else None,
                keyframe_paths=vm.keyframe_paths if vm else [],
                avg_brightness=vm.avg_brightness if vm else 0.0,
                avg_contrast=vm.avg_contrast if vm else 0.0,
                avg_saturation=vm.avg_saturation if vm else 0.0,
                avg_motion=vm.avg_motion if vm else 0.0,
                blur_score=vm.blur_score if vm else 0.0,
                face_count_avg=vm.face_count_avg if vm else 0.0,
                color_histogram=vm.color_histogram if vm else [],
            )
            db.add(row)
            scene_rows.append(row)
        db.commit()
        for r in scene_rows:
            db.refresh(r)

        _update_job(
            db, job, "Scene Detection", 46.0,
            f"Detected and sampled {len(scene_rows)} scenes.",
            metrics={"scene_count": len(scene_rows)},
        )

        # Stage 3: Audio Analysis (46 -> 58%)
        _update_job(db, job, "Audio Analysis", 48.0, "Extracting audio track and analyzing energy/silence...")
        audio_svc = AudioProcessingService()
        audio_path = audio_svc.extract_audio_wav(source_path, video.id) if meta.has_audio else None
        video.audio_path = str(audio_path) if audio_path else None
        db.commit()

        audio_metrics = audio_svc.analyze_scenes(audio_path, boundaries, fast_mode=fast_mode)
        am_by_idx = {am.scene_index: am for am in audio_metrics}
        for row in scene_rows:
            am = am_by_idx.get(row.scene_index)
            if am:
                row.audio_energy_db = am.audio_energy_db
                row.silence_ratio = am.silence_ratio
                row.onset_density = am.onset_density
        db.commit()
        _update_job(db, job, "Audio Analysis", 58.0, "Completed per-scene audio energy and onset analysis.")

        # Stage 4: Speech Transcription (58 -> 70%)
        if skip_transcription:
            transcripts = []
            _update_job(
                db, job, "Speech Transcription", 70.0,
                "Fast mode: deferring Whisper transcription to selected clip only (4x faster!).",
            )
        else:
            _update_job(db, job, "Speech Transcription", 60.0, "Generating timestamped speech transcript...")
            stt_svc = TranscriptionService()
            transcripts = stt_svc.transcribe_and_store(db, video.id, audio_path)
            _update_job(
                db, job, "Speech Transcription", 70.0,
                f"Transcribed {len(transcripts)} speech segment(s)."
                if transcripts
                else "No spoken transcript segments produced (proceeding with visual + audio analysis).",
                metrics={"transcript_segments": len(transcripts)},
            )

        # Stage 5: Visual Analysis & Scene Scoring (70 -> 86%)
        _update_job(db, job, "Visual Analysis", 72.0, "Analyzing visual content and scoring scenes...")
        vlm_svc = VisualAnalysisService()
        visual_insights = {}
        total_scenes = max(1, len(scene_rows))
        for i, s_row in enumerate(scene_rows):
            txt = TranscriptionService.get_text_for_range(transcripts, s_row.start_time, s_row.end_time)
            visual_insights[s_row.id] = vlm_svc.analyze_scene(s_row, video.category, txt)
            if i % 5 == 0 or i == total_scenes - 1:
                _update_job(
                    db, job, "Visual Analysis", 72.0 + ((i + 1) / total_scenes) * 10.0,
                    f"Analyzed scene {i + 1}/{total_scenes}",
                )

        scoring_svc = SceneScoringService()
        scoring_svc.score_and_persist(
            db, scene_rows, transcripts, visual_insights, meta.duration_seconds, video.category
        )
        # Refresh scenes to load analysis relationship
        scene_rows = (
            db.query(Scene)
            .filter(Scene.video_id == video.id)
            .order_by(Scene.scene_index)
            .all()
        )
        _update_job(db, job, "Visual Analysis", 86.0, "Computed weighted importance scores and repetition risk.")

        # Stage 6: Highlight Selection (86 -> 94%)
        _update_job(db, job, "Highlight Selection", 88.0, "Optimizing 5-minute and 10-minute highlight selections...")
        hl_svc = HighlightSelectionService()
        highlights = hl_svc.generate_both_highlights(
            db, video.id, scene_rows, transcripts, meta.duration_seconds
        )

        # Stage 7: Timeline Generation (94 -> 100%)
        _update_job(
            db, job, "Timeline Generation", 96.0,
            "Building chronological timelines with context preservation...",
        )
        metrics = {
            "short_duration_seconds": highlights["5m"].actual_duration_seconds,
            "extended_duration_seconds": highlights["10m"].actual_duration_seconds,
            "short_clips": len(highlights["5m"].clips),
            "extended_clips": len(highlights["10m"].clips),
            "short_status": highlights["5m"].status,
            "extended_status": highlights["10m"].status,
        }
        video.status = "analyzed"
        _update_job(
            db, job, "Completed", 100.0,
            "Analysis complete. 5-minute and 10-minute timelines are ready for preview or rendering.",
            status="completed",
            metrics=metrics,
        )
        # Clean up large raw extracted WAV temp audio to free disk space
        if audio_path and audio_path.exists() and settings.stt_provider == "disabled":
            try:
                audio_path.unlink()
            except OSError:
                pass
        return {"status": "completed", "video_id": video_id, "metrics": metrics}

    except Exception as exc:
        logger.exception("Analysis pipeline failed for video %s", video_id)
        db.rollback()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if job:
            job.error_message = str(exc)
            _update_job(db, job, "Failed", job.progress_percent, f"Analysis failed: {exc}", status="failed")
        if video:
            video.status = "failed"
            video.error_message = str(exc)
            db.commit()
        raise
    finally:
        db.close()


def run_render_pipeline(job_id: str, video_id: str, variants: list[str], editing_dict: dict) -> dict:
    """Render requested highlight variant(s) (5m and/or 10m) and validate every output."""
    db = SessionLocal()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if not job or not video:
            return {"status": "missing"}

        job.attempt_count += 1
        video.status = "rendering"
        db.commit()

        editing = EditingSettings(**editing_dict)
        audio_asset: Optional[AudioAsset] = None
        if editing.background_music and editing.audio_asset_id:
            audio_asset = db.query(AudioAsset).filter(AudioAsset.id == editing.audio_asset_id).first()

        render_svc = VideoRenderingService()
        validator = ExportValidationService()
        export_ids: list[str] = []

        ordered_variants = [v for v in ("5m", "10m") if v in variants]
        if not ordered_variants:
            raise ValueError("No valid highlight variants requested for rendering.")

        total_v = len(ordered_variants)
        for v_idx, variant in enumerate(ordered_variants):
            hl = (
                db.query(Highlight)
                .filter(Highlight.video_id == video.id, Highlight.variant == variant)
                .first()
            )
            if not hl:
                raise ValueError(f"Highlight '{variant}' does not exist. Run analysis first.")

            stage_name = "5-Minute Rendering" if variant == "5m" else "10-Minute Rendering"
            base_pct = (v_idx / total_v) * 92.0
            span_pct = (1.0 / total_v) * 92.0
            _update_job(db, job, stage_name, base_pct + 2.0, f"Starting {stage_name}...")

            export_row = ExportFile(
                video_id=video.id,
                highlight_id=hl.id,
                audio_asset_id=audio_asset.id if (editing.background_music and audio_asset) else None,
                variant=variant,
                filename=f"AI_Highlight_{'5_Minutes' if variant == '5m' else '10_Minutes'}.mp4",
                expected_duration_seconds=hl.actual_duration_seconds,
                aspect_ratio=editing.aspect_ratio,
                video_codec="h264",
                audio_codec="aac",
                editing_settings=editing.model_dump(),
                status="rendering",
            )
            db.add(export_row)
            db.commit()
            db.refresh(export_row)

            try:
                def _r_cb(frac: float, msg: str, _sn=stage_name, _bp=base_pct, _sp=span_pct) -> None:
                    _update_job(db, job, _sn, _bp + frac * _sp, msg)

                output = render_svc.render_highlight(
                    db=db,
                    video=video,
                    highlight=hl,
                    editing=editing,
                    audio_asset=audio_asset,
                    progress_cb=_r_cb,
                )

                validation = validator.validate(
                    file_path=output.output_path,
                    expected_duration_seconds=output.expected_duration,
                    expected_width=output.width,
                    expected_height=output.height,
                    max_file_size_mb=editing.max_file_size_mb,
                )

                export_row.file_path = str(output.output_path)
                export_row.filename = output.filename
                export_row.file_size_bytes = validation.file_size_bytes
                export_row.expected_duration_seconds = output.expected_duration
                export_row.actual_duration_seconds = validation.actual_duration_seconds
                export_row.width = validation.width or output.width
                export_row.height = validation.height or output.height
                export_row.fps = validation.fps or output.fps
                export_row.video_codec = validation.video_codec or "h264"
                export_row.audio_codec = validation.audio_codec or "aac"
                export_row.license_manifest = output.license_manifest
                export_row.validation_report = validation.report
                export_row.validation_passed = validation.passed
                export_row.status = "completed" if validation.passed else "completed_with_warnings"
                export_row.completed_at = datetime.now(timezone.utc)
                db.commit()
                export_ids.append(export_row.id)
            except Exception as inner_exc:
                export_row.status = "failed"
                export_row.error_message = str(inner_exc)
                export_row.completed_at = datetime.now(timezone.utc)
                db.commit()
                raise

        video.status = "completed"
        _update_job(
            db, job, "Completed", 100.0,
            f"Successfully rendered and validated {len(export_ids)} highlight video(s).",
            status="completed",
            metrics={"export_ids": export_ids},
        )
        return {"status": "completed", "export_ids": export_ids}

    except Exception as exc:
        logger.exception("Render pipeline failed for video %s", video_id)
        db.rollback()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if job:
            job.error_message = str(exc)
            _update_job(db, job, "Failed", job.progress_percent, f"Rendering failed: {exc}", status="failed")
        if video:
            video.status = "failed"
            video.error_message = str(exc)
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(bind=True, max_retries=2, default_retry_delay=10, name="aihs.analyze_video")
def analyze_video_task(self, job_id: str, video_id: str) -> dict:
    try:
        return run_analysis_pipeline(job_id, video_id)
    except Exception as exc:
        if self.request.retries < self.max_retries and "FFmpeg" not in str(exc):
            raise self.retry(exc=exc)
        raise


@celery_app.task(bind=True, max_retries=1, default_retry_delay=15, name="aihs.render_highlights")
def render_highlights_task(self, job_id: str, video_id: str, variants: list[str], editing_dict: dict) -> dict:
    return run_render_pipeline(job_id, video_id, variants, editing_dict)


def run_quick_clip_pipeline(
    job_id: str,
    video_id: str,
    clip_duration_seconds: int = 600,
    aspect_ratio: str = "9:16-fit",
    burn_captions: bool = True,
    max_file_size_mb: Optional[float] = 180.0,
    hindi_banner_enabled: bool = True,
    hindi_banner_line1: Optional[str] = None,
    hindi_banner_line2: Optional[str] = None,
    hindi_banner_bg_color: str = "#B19CD9",
    skip_start_seconds: float = 60.0,
    hindi_bottom_dialogue_enabled: bool = True,
    hindi_bottom_dialogue_text: Optional[str] = None,
    hindi_bottom_dialogue_bg_color: str = "#F7E017",
    skip_end_seconds: float = 60.0,
) -> dict:
    """One-click pipeline: analyze video -> pick single best continuous segment -> render -> validate."""
    db = SessionLocal()
    try:
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if not job or not video:
            return {"status": "missing"}

        # Step 1: Run fast analysis (skip slow full-video Whisper + librosa — transcribe ONLY selected clip!)
        run_analysis_pipeline(job_id, video_id, fast_mode=True, skip_transcription=True)

        # Reload after analysis commits
        db.expire_all()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if not job or not video or job.status == "failed":
            return {"status": "failed"}

        # Step 2: Select best continuous clip of requested length
        _update_job(
            db, job, "Selecting Best Clip", 60.0,
            f"Finding highest-scoring continuous {clip_duration_seconds // 60}-minute clip...",
        )
        scenes = (
            db.query(Scene)
            .filter(Scene.video_id == video.id)
            .order_by(Scene.scene_index)
            .all()
        )
        variant = "3m" if clip_duration_seconds == 180 else f"best_{clip_duration_seconds}s"
        hl = HighlightSelectionService().select_best_continuous_clip(
            db=db,
            video_id=video.id,
            scenes=scenes,
            video_duration=video.duration_seconds or sum(s.duration for s in scenes),
            target_seconds=clip_duration_seconds,
            variant=variant,
            skip_start_seconds=skip_start_seconds,
            skip_end_seconds=skip_end_seconds,
        )

        # Step 2b: Transcribe ONLY the selected clip audio window (4x faster than full 40-min video!)
        if video.has_audio and hl.clips:
            from app.models.transcript import Transcript as TranscriptModel
            from app.providers.factory import get_transcription_provider
            from app.services.ffmpeg_utils import run_ffmpeg

            clip_sel = hl.clips[0]
            _update_job(
                db, job, "Speech Transcription", 66.0,
                f"Transcribing selected {clip_sel.duration / 60.0:.1f}-minute clip only (fast mode)...",
            )
            clip_wav = get_settings().temp_dir / f"clip_{video.id[:8]}_{int(clip_sel.start_time)}.wav"
            try:
                src_audio = video.audio_path if (video.audio_path and Path(video.audio_path).exists()) else video.stored_path
                run_ffmpeg(
                    [
                        "-ss", f"{clip_sel.start_time:.3f}",
                        "-t", f"{clip_sel.duration:.3f}",
                        "-i", str(src_audio),
                        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                        str(clip_wav),
                    ],
                    timeout=180,
                )
                segs = get_transcription_provider().transcribe(clip_wav)
                db.query(TranscriptModel).filter(TranscriptModel.video_id == video.id).delete()
                for idx_s, seg in enumerate(segs):
                    db.add(
                        TranscriptModel(
                            video_id=video.id,
                            segment_index=idx_s,
                            start_time=round(clip_sel.start_time + seg.start_time, 3),
                            end_time=round(clip_sel.start_time + seg.end_time, 3),
                            text=seg.text,
                            language=seg.language,
                            confidence=seg.confidence,
                            words=None,
                        )
                    )
                db.commit()
                _update_job(
                    db, job, "Speech Transcription", 78.0,
                    f"Transcribed {len(segs)} clean speech segment(s) from selected clip.",
                    metrics={"transcript_segments": len(segs)},
                )
            except Exception as stt_exc:
                logger.warning("Fast clip transcription skipped (%s)", stt_exc)
            finally:
                if clip_wav.exists():
                    try:
                        clip_wav.unlink()
                    except OSError:
                        pass

        # Step 3: Render direct MP4 in ONE SINGLE FFmpeg pass (preserves original footage untouched)
        _update_job(db, job, "Rendering Best Clip", 82.0, "Rendering your direct download MP4 (single-pass turbo)...")
        editing = EditingSettings(
            color_grading=False,
            smooth_transitions=False,
            intro_card=False,
            outro_card=False,
            animated_captions=burn_captions,
            highlight_keywords=burn_captions,
            burn_subtitles=burn_captions,
            background_music=False,
            dialogue_enhancement=False,
            audio_normalization=True,
            aspect_ratio=aspect_ratio,
            resolution_height=1080,
            crf=21,
            max_file_size_mb=max_file_size_mb,
            hindi_banner_enabled=hindi_banner_enabled,
            hindi_banner_line1=hindi_banner_line1,
            hindi_banner_line2=hindi_banner_line2,
            hindi_banner_bg_color=hindi_banner_bg_color,
            hindi_bottom_dialogue_enabled=hindi_bottom_dialogue_enabled,
            hindi_bottom_dialogue_text=hindi_bottom_dialogue_text,
            hindi_bottom_dialogue_bg_color=hindi_bottom_dialogue_bg_color,
        )
        mins = max(1, int(round(clip_duration_seconds / 60)))
        export_row = ExportFile(
            video_id=video.id,
            highlight_id=hl.id,
            audio_asset_id=None,
            variant=variant,
            filename=f"AI_Best_Clip_{mins}_Minutes.mp4",
            expected_duration_seconds=hl.actual_duration_seconds,
            aspect_ratio=aspect_ratio,
            video_codec="h264",
            audio_codec="aac",
            editing_settings=editing.model_dump(),
            status="rendering",
        )
        db.add(export_row)
        db.commit()
        db.refresh(export_row)

        def _r_cb(frac: float, msg: str) -> None:
            _update_job(db, job, "Rendering Best Clip", 86.0 + frac * 12.0, msg)

        output = VideoRenderingService().render_highlight(
            db=db,
            video=video,
            highlight=hl,
            editing=editing,
            audio_asset=None,
            progress_cb=_r_cb,
        )
        validation = ExportValidationService().validate(
            file_path=output.output_path,
            expected_duration_seconds=output.expected_duration,
            expected_width=output.width,
            expected_height=output.height,
            max_file_size_mb=max_file_size_mb,
        )

        export_row.file_path = str(output.output_path)
        export_row.filename = output.filename
        export_row.file_size_bytes = validation.file_size_bytes
        export_row.expected_duration_seconds = output.expected_duration
        export_row.actual_duration_seconds = validation.actual_duration_seconds
        export_row.width = validation.width or output.width
        export_row.height = validation.height or output.height
        export_row.fps = validation.fps or output.fps
        export_row.video_codec = validation.video_codec or "h264"
        export_row.audio_codec = validation.audio_codec or "aac"
        export_row.license_manifest = output.license_manifest
        export_row.validation_report = validation.report
        export_row.validation_passed = validation.passed
        export_row.status = "completed" if validation.passed else "completed_with_warnings"
        export_row.completed_at = datetime.now(timezone.utc)
        video.status = "completed"
        db.commit()

        best_clip = hl.clips[0] if hl.clips else None
        freed_mb = 0.0
        if get_settings().auto_cleanup_source_after_render:
            from app.services.storage_cleanup_service import StorageCleanupService

            cleaned = StorageCleanupService().cleanup_source_artifacts(db, video)
            freed_mb = round(cleaned["freed_bytes"] / (1024 * 1024), 2)

        metrics = {
            "export_id": export_row.id,
            "filename": export_row.filename,
            "download_url": f"/api/exports/{export_row.id}/download",
            "stream_url": f"/api/exports/{export_row.id}/stream",
            "actual_duration_seconds": validation.actual_duration_seconds or hl.actual_duration_seconds,
            "clip_start_time": best_clip.start_time if best_clip else 0.0,
            "clip_end_time": best_clip.end_time if best_clip else hl.actual_duration_seconds,
            "clip_score": best_clip.score_snapshot if best_clip else 0.0,
            "selection_reason": best_clip.selection_reason if best_clip else "",
            "shortfall_warning": hl.shortfall_warning,
            "validation_passed": validation.passed,
            "social_bio_hindi": (output.license_manifest or {}).get("social_bio_hindi", ""),
            "static_bottom_dialogue": (output.license_manifest or {}).get("static_bottom_dialogue"),
            "cleaned_source_mb": freed_mb,
        }
        _update_job(
            db, job, "Completed", 100.0,
            "Best clip ready for direct download!",
            status="completed",
            metrics=metrics,
        )
        return {"status": "completed", **metrics}
    except Exception as exc:
        logger.exception("Quick-clip pipeline failed for video %s", video_id)
        db.rollback()
        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        video = db.query(Video).filter(Video.id == video_id).first()
        if job:
            job.error_message = str(exc)
            _update_job(db, job, "Failed", job.progress_percent, f"Quick clip failed: {exc}", status="failed")
        if video:
            video.status = "failed"
            video.error_message = str(exc)
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(bind=True, max_retries=1, default_retry_delay=10, name="aihs.quick_clip")
def quick_clip_task(
    self,
    job_id: str,
    video_id: str,
    clip_duration_seconds: int = 600,
    aspect_ratio: str = "9:16-fit",
    burn_captions: bool = True,
    max_file_size_mb: Optional[float] = 180.0,
    hindi_banner_enabled: bool = True,
    hindi_banner_line1: Optional[str] = None,
    hindi_banner_line2: Optional[str] = None,
    hindi_banner_bg_color: str = "#B19CD9",
    skip_start_seconds: float = 60.0,
    hindi_bottom_dialogue_enabled: bool = True,
    hindi_bottom_dialogue_text: Optional[str] = None,
    hindi_bottom_dialogue_bg_color: str = "#F7E017",
    skip_end_seconds: float = 60.0,
) -> dict:
    return run_quick_clip_pipeline(
        job_id,
        video_id,
        clip_duration_seconds,
        aspect_ratio,
        burn_captions,
        max_file_size_mb,
        hindi_banner_enabled,
        hindi_banner_line1,
        hindi_banner_line2,
        hindi_banner_bg_color,
        skip_start_seconds,
        hindi_bottom_dialogue_enabled,
        hindi_bottom_dialogue_text,
        hindi_bottom_dialogue_bg_color,
        skip_end_seconds,
    )
