from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.video.audio.bgm_catalog import build_builtin_bgm_preview

router = APIRouter(prefix="/internal/video", tags=["video-audio-preview"])


@router.get("/bgm/{bgm_id}/preview")
def preview_builtin_bgm(bgm_id: str) -> dict[str, Any]:
    payload = build_builtin_bgm_preview(bgm_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="内置配乐不存在。")
    return payload
