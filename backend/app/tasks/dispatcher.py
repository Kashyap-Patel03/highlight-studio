"""Task dispatcher routing background jobs to Celery/Redis or a local thread pool."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.tasks.pipeline_tasks import (
    analyze_video_task,
    quick_clip_task,
    render_highlights_task,
    run_analysis_pipeline,
    run_quick_clip_pipeline,
    run_render_pipeline,
)

logger = logging.getLogger(__name__)
_local_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aihs-worker")


def dispatch_analysis_job(job_id: str, video_id: str) -> str:
    settings = get_settings()
    if settings.task_runner.lower() == "celery":
        try:
            async_res = analyze_video_task.delay(job_id, video_id)
            return str(async_res.id)
        except Exception as exc:
            logger.warning("Celery dispatch failed (%s); falling back to local runner", exc)

    _local_executor.submit(_safe_call, run_analysis_pipeline, job_id, video_id)
    return f"local-{job_id}"


def dispatch_render_job(job_id: str, video_id: str, variants: list[str], editing_dict: dict) -> str:
    settings = get_settings()
    if settings.task_runner.lower() == "celery":
        try:
            async_res = render_highlights_task.delay(job_id, video_id, variants, editing_dict)
            return str(async_res.id)
        except Exception as exc:
            logger.warning("Celery render dispatch failed (%s); falling back to local runner", exc)

    _local_executor.submit(_safe_call, run_render_pipeline, job_id, video_id, variants, editing_dict)
    return f"local-{job_id}"


def dispatch_quick_clip_job(
    job_id: str,
    video_id: str,
    clip_duration_seconds: int = 600,
    aspect_ratio: str = "9:16-fit",
    burn_captions: bool = True,
    max_file_size_mb: float | None = 180.0,
    hindi_banner_enabled: bool = True,
    hindi_banner_line1: str | None = None,
    hindi_banner_line2: str | None = None,
    hindi_banner_bg_color: str = "#B19CD9",
    skip_start_seconds: float = 60.0,
    hindi_bottom_dialogue_enabled: bool = True,
    hindi_bottom_dialogue_text: str | None = None,
    hindi_bottom_dialogue_bg_color: str = "#F7E017",
    skip_end_seconds: float = 60.0,
) -> str:
    settings = get_settings()
    if settings.task_runner.lower() == "celery":
        try:
            async_res = quick_clip_task.delay(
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
            return str(async_res.id)
        except Exception as exc:
            logger.warning("Celery quick-clip dispatch failed (%s); falling back to local runner", exc)

    _local_executor.submit(
        _safe_call,
        run_quick_clip_pipeline,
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
    return f"local-{job_id}"


def _safe_call(fn, *args, **kwargs) -> None:
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        logger.error("Local background task %s failed: %s", fn.__name__, exc)
