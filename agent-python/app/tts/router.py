from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.tts.edge_tts_service import VOICE_PRESETS, TtsError, synthesize_speech

router = APIRouter(prefix="/internal/tts", tags=["tts"])


class SynthesizeRequest(BaseModel):
    text: Any = ""
    voice: str = VOICE_PRESETS[0]["id"]
    rate: Any = 0


@router.get("/voices")
async def get_voices() -> dict[str, Any]:
    return {"voices": list(VOICE_PRESETS)}


@router.post("/synthesize")
async def post_synthesize(req: SynthesizeRequest) -> dict[str, Any]:
    try:
        return await synthesize_speech(
            text=req.text,
            voice=req.voice,
            rate=req.rate,
            timeout_sec=settings.tts_timeout_sec,
        )
    except TtsError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
