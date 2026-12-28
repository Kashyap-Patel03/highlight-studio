"""Processing job schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class ProcessingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    video_id: str
    celery_task_id: Optional[str] = None
    job_type: str
    status: str
    current_stage: str
    progress_percent: float
    stage_message: Optional[str] = None
    stage_metrics: Optional[dict[str, Any]] = None
    attempt_count: int
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
