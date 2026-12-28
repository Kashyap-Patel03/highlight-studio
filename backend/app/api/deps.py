"""Shared FastAPI dependencies (auth, DB user resolution, video ownership)."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token, hash_password
from app.models.user import User
from app.models.video import Video

DEFAULT_USER_EMAIL = "studio@highlightstudio.local"
_bearer = HTTPBearer(auto_error=False)


def ensure_default_user(db: Session) -> User:
    user = db.query(User).filter(User.email == DEFAULT_USER_EMAIL).first()
    if user:
        return user
    user = User(
        id=str(uuid.uuid4()),
        email=DEFAULT_USER_EMAIL,
        full_name="Studio Workspace",
        password_hash=hash_password("ChangeMe!LocalStudio2026"),
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> User:
    settings = get_settings()
    raw_token = credentials.credentials if credentials else token

    if raw_token:
        user_id = decode_access_token(raw_token)
        if user_id:
            user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
            if user:
                return user
        if settings.auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
            )

    if settings.auth_required:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    return ensure_default_user(db)


def get_owned_video(
    video_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Video:
    video = db.query(Video).filter(Video.id == video_id, Video.user_id == user.id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return video
