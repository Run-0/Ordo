from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.tts.edge_tts_service import VOICE_PRESETS, TtsError, synthesize_speech

router = APIRouter(prefix="/internal/tts", tags=["tts"])
_SHORT_SYNTH_CACHE: dict[tuple[str, int, str], dict[str, Any]] = {}
_SHORT_SYNTH_CACHE_MAX = 32


class SynthesizeRequest(BaseModel):
    text: Any = ""
    voice: str = VOICE_PRESETS[0]["id"]
    rate: Any = 0


@router.get("/voices")
async def get_voices() -> dict[str, Any]:
    return {"voices": list(VOICE_PRESETS)}


@router.post("/synthesize")
async def post_synthesize(req: SynthesizeRequest) -> dict[str, Any]:
    clean_text = req.text.strip() if isinstance(req.text, str) else ""
    try:
        numeric_rate = round(float(req.rate if req.rate is not None else 0))
    except (TypeError, ValueError):
        numeric_rate = 0
    cache_key = (str(req.voice or VOICE_PRESETS[0]["id"]), numeric_rate, clean_text)
    if clean_text and len(clean_text) <= 80 and cache_key in _SHORT_SYNTH_CACHE:
        return dict(_SHORT_SYNTH_CACHE[cache_key])
    try:
        result = await synthesize_speech(
            text=req.text,
            voice=req.voice,
            rate=req.rate,
            timeout_sec=settings.tts_timeout_sec,
        )
        if clean_text and len(clean_text) <= 80:
            if len(_SHORT_SYNTH_CACHE) >= _SHORT_SYNTH_CACHE_MAX:
                _SHORT_SYNTH_CACHE.pop(next(iter(_SHORT_SYNTH_CACHE)))
            _SHORT_SYNTH_CACHE[cache_key] = dict(result)
        return result
    except TtsError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
