"""Copyright-safe audio asset management endpoints."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import ensure_within_directory, sanitize_filename
from app.models.audio_asset import AudioAsset
from app.models.user import User
from app.schemas.export import AudioAssetResponse
from app.services.audio_asset_service import AudioAssetService

router = APIRouter()
ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"}


@router.get("/audio", response_model=list[AudioAssetResponse])
def list_audio_assets(
    asset_type: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    AudioAssetService().ensure_builtin_assets(db)
    q = db.query(AudioAsset).filter(
        (AudioAsset.is_builtin.is_(True)) | (AudioAsset.uploaded_by_user_id == user.id)
    )
    if asset_type in ("music", "sfx"):
        q = q.filter(AudioAsset.asset_type == asset_type)
    return [AudioAssetResponse.model_validate(a) for a in q.order_by(AudioAsset.is_builtin.desc(), AudioAsset.title).all()]


@router.post("/audio", response_model=AudioAssetResponse, status_code=status.HTTP_201_CREATED)
async def upload_audio_asset(
    file: UploadFile = File(...),
    title: str = Form(...),
    asset_type: str = Form("music"),
    mood: str = Form("neutral"),
    artist_creator: str = Form(...),
    license_type: str = Form(...),
    license_source: str = Form(...),
    license_url: Optional[str] = Form(None),
    attribution_text: Optional[str] = Form(None),
    commercial_use_allowed: bool = Form(True),
    allowed_platforms: str = Form('["youtube","website","internal"]'),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    settings = get_settings()
    raw_name = file.filename or "audio.wav"
    ext = Path(raw_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported audio format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO_EXTS))}",
        )
    if asset_type not in ("music", "sfx"):
        asset_type = "music"

    try:
        platforms = json.loads(allowed_platforms)
        if not isinstance(platforms, list):
            platforms = []
    except Exception:
        platforms = [p.strip() for p in allowed_platforms.split(",") if p.strip()]

    asset_id = str(uuid.uuid4())
    target_dir = settings.assets_music_dir if asset_type == "music" else settings.assets_sfx_dir
    dest = ensure_within_directory(target_dir / f"{asset_id}_{sanitize_filename(raw_name)}", target_dir)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Audio file is empty.")
    dest.write_bytes(data)

    duration = 0.0
    try:
        import soundfile as sf

        info = sf.info(str(dest))
        duration = round(float(info.duration), 2)
    except Exception:
        duration = 0.0

    asset = AudioAsset(
        id=asset_id,
        uploaded_by_user_id=user.id,
        title=title.strip()[:200],
        asset_type=asset_type,
        mood=mood.strip()[:64],
        artist_creator=artist_creator.strip()[:200],
        file_path=str(dest),
        duration_seconds=duration,
        license_type=license_type.strip()[:120],
        license_source=license_source.strip()[:255],
        license_url=license_url.strip()[:500] if license_url else None,
        attribution_text=attribution_text.strip() if attribution_text else None,
        commercial_use_allowed=commercial_use_allowed,
        allowed_platforms=platforms,
        is_builtin=False,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return AudioAssetResponse.model_validate(asset)


@router.get("/audio/{asset_id}/preview")
def preview_audio_asset(
    asset_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    asset = db.query(AudioAsset).filter(AudioAsset.id == asset_id).first()
    if not asset or (not asset.is_builtin and asset.uploaded_by_user_id != user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audio asset not found.")
    path = Path(asset.file_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audio file missing on disk.")
    return FileResponse(str(path), filename=path.name)
