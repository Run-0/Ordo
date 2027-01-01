from __future__ import annotations

import asyncio
import base64
from fastapi.testclient import TestClient
import pytest

from app.config import settings
from app.main import app
from app.tts.edge_tts_service import (
    VOICE_PRESETS,
    TtsError,
    infer_motion_for_scene,
    normalize_motion,
    normalize_speech_text,
    synthesize_speech,
)


class _FakeCommunicator:
    def __init__(self, chunks, delay_sec: float = 0.0):
        self._chunks = chunks
        self._delay_sec = delay_sec

    async def stream(self):
        for chunk in self._chunks:
            if self._delay_sec > 0:
                await asyncio.sleep(self._delay_sec)
            yield chunk


def test_normalize_speech_text_converts_math_and_brackets():
    raw = "【原题】求 ∫_0^π sin²x dx，用 \\frac{1}{2} 和 π²/4 [1]"
    cleaned = normalize_speech_text(raw)
    assert "先看原题" in cleaned
    assert "2 分之 1" in cleaned
    assert "4 分之派的平方" in cleaned
    assert "[1]" not in cleaned
    assert "【" not in cleaned


def test_normalize_and_infer_motion_blocks():
    hook = infer_motion_for_scene(badge="开场", visual_text="今天讲透定积分秒杀法", index=0)
    assert hook["type"] == "highlight"

    ans = infer_motion_for_scene(badge="最终答案", visual_text="π²/4", index=3)
    assert ans["type"] == "stat"
    assert ans["value"] == "π²/4"

    curve = infer_motion_for_scene(badge="图像", visual_text="sin x 对称曲线变化", index=2)
    assert curve["type"] == "curve"
    assert curve["xLabel"] == "0 → π"

    bad_bars = normalize_motion({"type": "bars", "items": [{"label": "A", "value": 10}]}, {"type": "highlight", "text": "兜底金句"})
    assert bad_bars["type"] == "highlight"
    assert bad_bars["text"] == "兜底金句"


@pytest.mark.asyncio
async def test_synthesize_speech_mock_success_and_validation():
    fake_mp3 = b"ID3" + b"\x00" * 6000
    fake_chunks = [
        {"type": "WordBoundary", "offset": 1_000_000, "duration": 2_500_000, "text": "你好"},
        {"type": "audio", "data": fake_mp3[:3000]},
        {"type": "WordBoundary", "offset": 4_000_000, "duration": 3_000_000, "text": "世界"},
        {"type": "audio", "data": fake_mp3[3000:]},
    ]
    res = await synthesize_speech(
        text="你好，世界！",
        voice=VOICE_PRESETS[1]["id"],
        rate=15,
        communicator_factory=lambda _t, _v, _r: _FakeCommunicator(fake_chunks),
    )
    assert res["mimeType"] == "audio/mpeg"
    assert base64.b64decode(res["audioBase64"]) == fake_mp3
    assert res["voice"] == "zh-CN-XiaoxiaoNeural:warm"
    assert res["rate"] == 15
    assert res["durationMs"] >= 1000
    assert len(res["words"]) == 2
    assert res["words"][0] == {"offsetMs": 100, "durationMs": 250, "text": "你好"}

    with pytest.raises(TtsError) as exc_voice:
        await synthesize_speech(text="测试", voice="en-US-Invalid")
    assert exc_voice.value.status_code == 400

    with pytest.raises(TtsError) as exc_rate:
        await synthesize_speech(text="测试", rate=60)
    assert exc_rate.value.status_code == 400

    with pytest.raises(TtsError) as exc_timeout:
        await synthesize_speech(
            text="超时测试",
            timeout_sec=0.05,
            communicator_factory=lambda _t, _v, _r: _FakeCommunicator(fake_chunks, delay_sec=0.2),
        )
    assert exc_timeout.value.status_code == 503


def test_tts_voices_endpoint_contract():
    client = TestClient(app)
    r_unauth = client.get("/internal/tts/voices")
    assert r_unauth.status_code == 401

    r_ok = client.get("/internal/tts/voices", headers={"X-Internal-Token": settings.internal_token})
    assert r_ok.status_code == 200
    voices = r_ok.json()["voices"]
    assert len(voices) == 9
    assert voices[0]["id"] == "zh-CN-XiaoxiaoNeural"
