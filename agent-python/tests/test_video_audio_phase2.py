from __future__ import annotations

import base64
import io
import math
from pathlib import Path
import struct
import subprocess
import wave


def _make_sine_wav_bytes(duration_sec: float = 0.8, freq_hz: float = 320.0, sample_rate: int = 24000) -> bytes:
    n_samples = max(1, int(round(duration_sec * sample_rate)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray(n_samples * 2)
        for i in range(n_samples):
            val = math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)) * 0.25
            struct.pack_into("<h", frames, i * 2, int(val * 32767))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _fake_tts_factory(duration_ms: int = 1200):
    wav_b64 = base64.b64encode(_make_sine_wav_bytes(duration_ms / 1000.0)).decode("ascii")

    async def _fake_tts(*, text: str = "", voice: str = "zh-CN-XiaoxiaoNeural", rate: int = 0, **_kwargs):
        words = [
            {"offsetMs": 0, "durationMs": 420, "text": text[:4] or "旁白"},
            {"offsetMs": 460, "durationMs": 480, "text": text[4:8] or "继续"},
        ]
        return {
            "audioBase64": wav_b64,
            "mimeType": "audio/wav",
            "durationMs": duration_ms,
            "words": words,
            "voice": voice,
            "rate": rate,
        }

    return _fake_tts


def test_align_scene_narration_real_ffmpeg_and_word_boundary(tmp_path: Path):
    from app.video.audio.narration_align import align_scene_narration

    subtitles = [
        {"index": 1, "startSec": 0.0, "endSec": 1.0, "text": "你以为概率只是课本里的数字", "mode": "center_blank", "drawMode": "blank"},
        {"index": 2, "startSec": 1.0, "endSec": 2.0, "text": "其实它藏在每一次抛硬币里", "mode": "bottom", "drawMode": "concrete_action"},
        {"index": 3, "startSec": 2.0, "endSec": 3.0, "text": "哪怕连出十次正面下一次仍是对半", "mode": "bottom", "drawMode": "concrete_action"},
    ]
    out_mp3 = tmp_path / "scene_narration.mp3"
    res = align_scene_narration(
        subtitles=subtitles,
        voice_id="zh-CN-YunxiNeural",
        work_dir=tmp_path / "work",
        out_audio_path=out_mp3,
        tts_fn=_fake_tts_factory(duration_ms=1350),
    )

    assert res["ok"] is True
    assert out_mp3.is_file() and out_mp3.stat().st_size > 2000
    assert res["voiceId"] == "zh-CN-YunxiNeural"
    aligned = res["subtitles"]
    assert len(aligned) == 3
    # Cue 1 starts at opening breath 0.25s; each cue advances monotonically by speech + gap
    assert aligned[0]["startSec"] == 0.25
    assert aligned[0]["endSec"] > 1.7
    assert aligned[1]["startSec"] == aligned[0]["endSec"]
    assert aligned[2]["startSec"] == aligned[1]["endSec"]
    assert res["durationSec"] >= aligned[-1]["endSec"]
    # WordBoundary offsets are shifted to global scene timestamps
    words = res["audioWords"]
    assert len(words) == 6
    assert words[0]["offsetMs"] == 250
    assert words[2]["offsetMs"] == int(round(aligned[1]["startSec"] * 1000))


def test_mux_final_video_narrated_with_ducked_bgm_and_silent_export(tmp_path: Path):
    from app.video.audio.mux import mux_final_video, resolve_ffmpeg_bin

    ff = resolve_ffmpeg_bin()
    clip1 = tmp_path / "s1.mp4"
    clip2 = tmp_path / "s2.mp4"
    for clip, color in ((clip1, "#0b1221"), (clip2, "#162238")):
        subprocess.run(
            [ff, "-y", "-f", "lavfi", "-i", f"color=c={color}:s=320x180:d=1.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
            capture_output=True, check=True, timeout=25,
        )
    nar1 = tmp_path / "nar1.wav"
    nar2 = tmp_path / "nar2.wav"
    bgm = tmp_path / "user_bgm.wav"
    nar1.write_bytes(_make_sine_wav_bytes(1.1, 440.0))
    nar2.write_bytes(_make_sine_wav_bytes(1.1, 520.0))
    bgm.write_bytes(_make_sine_wav_bytes(3.5, 180.0))

    scenes = [
        {
            "clipPath": str(clip1),
            "audioPath": str(nar1),
            "durationSec": 1.5,
            "subtitles": [{"startSec": 0.2, "endSec": 1.3, "text": "第一段配音"}],
            "sfxEvents": [{"at": 0.1, "type": "tick", "gain": 0.4}],
        },
        {
            "clipPath": str(clip2),
            "audioPath": str(nar2),
            "durationSec": 1.5,
            "subtitles": [{"startSec": 0.2, "endSec": 1.3, "text": "第二段配音"}],
            "sfxEvents": [],
        },
    ]

    out_nar = tmp_path / "narrated_final.mp4"
    out_nar_srt = tmp_path / "narrated_final.srt"
    nar_res = mux_final_video(
        scenes=scenes,
        output_mp4_path=out_nar,
        output_srt_path=out_nar_srt,
        audio_mode="narrated",
        bgm_path=bgm,
        work_dir=tmp_path / "mux_nar",
        ffmpeg_bin=ff,
    )
    assert nar_res["audioMode"] == "narrated"
    assert nar_res["narrationTrackCount"] == 2
    assert out_nar.is_file() and out_nar.stat().st_size > 2000
    srt_text = out_nar_srt.read_text(encoding="utf-8")
    assert "第一段配音" in srt_text and "第二段配音" in srt_text

    # Dual-track export: silent override still produces silent MP4 + SRT cleanly
    out_silent = tmp_path / "silent_final.mp4"
    out_silent_srt = tmp_path / "silent_final.srt"
    sil_res = mux_final_video(
        scenes=scenes,
        output_mp4_path=out_silent,
        output_srt_path=out_silent_srt,
        audio_mode="silent",
        work_dir=tmp_path / "mux_silent",
        ffmpeg_bin=ff,
    )
    assert sil_res["silentExport"] is True and sil_res["audioMode"] == "silent"
    assert out_silent.is_file() and out_silent.stat().st_size > 1000


def test_storyboard_pipeline_and_refresh_timing_narrated_mode(tmp_path: Path, monkeypatch):
    from app.tts.edge_tts_service import TtsError
    from app.video.audio import narration_align as na_mod
    from app.video.storage import LocalVolumeStorage
    from app.video.workflows.storyboard_graph import refresh_scene_timing, run_storyboard_pipeline

    storage = LocalVolumeStorage(tmp_path / "media")
    monkeypatch.setattr(na_mod, "get_default_storage", lambda: storage)
    monkeypatch.setattr(na_mod, "synthesize_speech", _fake_tts_factory(duration_ms=1100))

    sb = run_storyboard_pipeline(
        topic="大数定律的直觉",
        knowledge_mode="NONE",
        audio_mode="narrated",
        aspect_ratio="9:16",
        voice_id="zh-CN-YunxiNeural",
        user_id=7,
        project_id="vproj_p2",
        scene_count=2,
        synthesize_tts=True,
        llm_config=None,
    )
    assert len(sb["scenes"]) == 2
    for sc in sb["scenes"]:
        assert sc["audioUrl"].startswith("/api/video/media/u_7/projects/vproj_p2/tts/")
        assert sc["audioDurationMs"] >= 4000
        assert len(sc["audioWords"]) > 0
        key = sc["audioUrl"].removeprefix("/api/video/media/")
        saved = storage.resolve_local_path(key)
        assert saved is not None and saved.is_file() and saved.stat().st_size > 1000

    refreshed = refresh_scene_timing(
        audio_mode="narrated",
        subtitles=[
            {"index": 1, "startSec": 0.0, "endSec": 2.0, "text": "重新微调的配音第一句"},
            {"index": 2, "startSec": 2.0, "endSec": 4.0, "text": "重新微调的配音第二句"},
        ],
        user_id=7,
        project_id="vproj_p2",
        scene_id="vsc_1",
        voice_id="zh-CN-YunjianNeural:cinema",
        synthesize_tts=True,
    )
    assert refreshed["audioUrl"].startswith("/api/video/media/u_7/projects/vproj_p2/tts/vsc_1_")
    assert len(refreshed["subtitles"]) == 2
    assert len(refreshed["audioWords"]) == 4

    # Graceful fallback when TTS service is unreachable
    async def _failing_tts(**_kwargs):
        raise TtsError("离线模拟超时", 503)

    monkeypatch.setattr(na_mod, "synthesize_speech", _failing_tts)
    fallback = refresh_scene_timing(
        audio_mode="narrated",
        subtitles=[{"index": 1, "startSec": 0.0, "endSec": 4.5, "text": "离线测试"}],
        user_id=7,
        project_id="vproj_p2",
        scene_id="vsc_2",
        synthesize_tts=True,
    )
    assert fallback["audioUrl"] == ""
    assert "配音合成暂不可用" in fallback.get("ttsWarning", "")
