"""Processing job status polling endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.job import ProcessingJob
from app.models.user import User
from app.models.video import Video
from app.schemas.job import ProcessingJobResponse

router = APIRouter()


@router.get("/{job_id}", response_model=ProcessingJobResponse)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = (
        db.query(ProcessingJob)
        .join(Video, ProcessingJob.video_id == Video.id)
        .filter(ProcessingJob.id == job_id, Video.user_id == user.id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processing job not found.")
    return ProcessingJobResponse.model_validate(job)
