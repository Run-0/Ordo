from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable
import uuid

from app.tts.edge_tts_service import (
    LEGACY_VOICE_REMAP,
    TtsError,
    VALID_VOICE_IDS,
    VOICE_PRESETS,
    synthesize_speech,
)
from app.video.audio.mux import resolve_ffmpeg_bin
from app.video.path_guard import make_safe_work_dir
from app.video.storage import MediaStorage, get_default_storage

DEFAULT_VOICE_ID = VOICE_PRESETS[0]["id"]


def normalize_voice_id(raw: Any) -> str:
    clean = str(raw or "").strip()
    mapped = LEGACY_VOICE_REMAP.get(clean, clean)
    return mapped if mapped in VALID_VOICE_IDS else DEFAULT_VOICE_ID


def _run_coro(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _render_aligned_narration_audio(
    cue_tracks: list[tuple[int, Path]],
    *,
    total_duration_sec: float,
    out_audio_path: Path,
    ffmpeg_bin: str,
) -> Path:
    """Places each synthesized cue audio at its exact subtitle startMs onto a clean track."""
    out_audio_path.parent.mkdir(parents=True, exist_ok=True)
    dur_str = f"{max(1.0, float(total_duration_sec)):.3f}"
    inputs: list[str] = ["-f", "lavfi", "-t", dur_str, "-i", "anullsrc=r=44100:cl=mono"]
    filters: list[str] = ["[0:a]aformat=sample_rates=44100:channel_layouts=mono[base]"]
    labels: list[str] = ["[base]"]

    for idx, (delay_ms, clip_path) in enumerate(cue_tracks, start=1):
        inputs.extend(["-i", str(clip_path)])
        safe_delay = max(0, int(delay_ms))
        lbl = f"c{idx}"
        filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=mono,adelay={safe_delay}|{safe_delay}[{lbl}]")
        labels.append(f"[{lbl}]")

    if len(labels) == 1:
        filters.append("[base]alimiter=limit=0.95[aout]")
    else:
        filters.append(
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
        )

    is_wav = out_audio_path.suffix.lower() == ".wav"
    codec_args = ["-c:a", "pcm_s16le"] if is_wav else ["-c:a", "libmp3lame", "-b:a", "128k"]
    cmd = [
        ffmpeg_bin, "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[aout]",
        "-t", dur_str,
        *codec_args,
        str(out_audio_path),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("FFmpeg 合成配音音轨超时。") from exc
    except subprocess.CalledProcessError as exc:
        tail = (exc.stderr or b"").decode("utf-8", errors="ignore")[-300:].strip()
        raise RuntimeError(f"FFmpeg 合成配音音轨失败 (exit={exc.returncode}): {tail}") from exc
    return out_audio_path


async def _synthesize_cues_async(
    cue_texts: list[str],
    *,
    voice_id: str,
    tts_fn: Callable[..., Any],
) -> list[dict[str, Any]]:
    sem = asyncio.Semaphore(3)

    async def _one(txt: str) -> dict[str, Any]:
        async with sem:
            return await tts_fn(text=txt, voice=voice_id, rate=0)

    return list(await asyncio.gather(*(_one(t) for t in cue_texts)))


def align_scene_narration(
    *,
    subtitles: list[dict[str, Any]] | None,
    narration: str = "",
    voice_id: str = DEFAULT_VOICE_ID,
    work_dir: Path,
    out_audio_path: Path,
    tts_fn: Callable[..., Any] | None = None,
    ffmpeg_bin: str | None = None,
) -> dict[str, Any]:
    """
    Audio-first narration alignment:
    1. Synthesizes each subtitle cue via edge-tts (with WordBoundary timestamps).
    2. Derives exact zero-drift subtitle startSec/endSec and scene durationSec from real speech duration.
    3. Combines cue clips onto a single aligned MP3/WAV track placed at exact startMs offsets.
    """
    safe_voice = normalize_voice_id(voice_id)
    raw_subs = [dict(s) for s in (subtitles or []) if isinstance(s, dict) and str(s.get("text") or "").strip()]
    use_subtitles = bool(raw_subs)
    if use_subtitles:
        cue_texts = [str(s["text"]).strip() for s in raw_subs]
    else:
        clean_nar = str(narration or "").strip()
        if not clean_nar:
            return {"ok": False, "warning": "该段落无配音文案，已跳过语音合成。"}
        cue_texts = [clean_nar]

    synth = tts_fn or synthesize_speech
    tts_results = _run_coro(_synthesize_cues_async(cue_texts, voice_id=safe_voice, tts_fn=synth))

    work_dir.mkdir(parents=True, exist_ok=True)
    cursor_sec = 0.25
    aligned_subs: list[dict[str, Any]] = []
    all_words: list[dict[str, Any]] = []
    cue_tracks: list[tuple[int, Path]] = []

    for idx, res in enumerate(tts_results):
        audio_b64 = str(res.get("audioBase64") or "")
        raw_bytes = base64.b64decode(audio_b64) if audio_b64 else b""
        if not raw_bytes:
            raise TtsError("配音合成返回空音频数据。", 503)
        ext = ".wav" if raw_bytes[:4] == b"RIFF" else ".mp3"
        cue_file = work_dir / f"cue_{idx}{ext}"
        cue_file.write_bytes(raw_bytes)

        words = res.get("words") if isinstance(res.get("words"), list) else []
        dur_ms = int(res.get("durationMs") or 1200)
        last_word_ms = (
            int(words[-1].get("offsetMs", 0)) + int(words[-1].get("durationMs", 200)) + 160
            if words
            else 0
        )
        speech_sec = max(0.75, max(dur_ms, last_word_ms) / 1000.0)
        cue_meta = raw_subs[idx] if use_subtitles else {}
        is_blank = cue_meta.get("drawMode") == "blank" or cue_meta.get("mode") == "center_blank"
        gap_sec = 0.42 if is_blank else 0.28

        start_sec = round(cursor_sec, 2)
        end_sec = round(cursor_sec + speech_sec + gap_sec, 2)
        start_ms = int(round(start_sec * 1000))
        cue_tracks.append((start_ms, cue_file))

        for w in words:
            if not isinstance(w, dict):
                continue
            w_txt = str(w.get("text") or "").strip()
            if not w_txt:
                continue
            all_words.append({
                "offsetMs": start_ms + max(0, int(w.get("offsetMs", 0))),
                "durationMs": max(20, int(w.get("durationMs", 180))),
                "text": w_txt,
            })

        if use_subtitles:
            updated_sub = dict(cue_meta)
            updated_sub["index"] = idx + 1
            updated_sub["startSec"] = start_sec
            updated_sub["endSec"] = end_sec
            aligned_subs.append(updated_sub)

        cursor_sec = end_sec

    total_duration_sec = round(max(4.0, cursor_sec + 0.35), 3)
    if aligned_subs:
        aligned_subs[-1]["endSec"] = round(max(aligned_subs[-1]["endSec"], total_duration_sec - 0.12), 2)

    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    _render_aligned_narration_audio(
        cue_tracks,
        total_duration_sec=total_duration_sec,
        out_audio_path=out_audio_path,
        ffmpeg_bin=ff,
    )
    return {
        "ok": True,
        "audioPath": str(out_audio_path),
        "durationSec": total_duration_sec,
        "audioDurationMs": int(round(total_duration_sec * 1000)),
        "subtitles": aligned_subs if use_subtitles else list(subtitles or []),
        "audioWords": all_words,
        "voiceId": safe_voice,
    }


def synthesize_and_store_scene_narration(
    *,
    subtitles: list[dict[str, Any]] | None,
    narration: str = "",
    voice_id: str = DEFAULT_VOICE_ID,
    user_id: int | None = None,
    project_id: str = "",
    scene_tag: str = "scene",
    storage: MediaStorage | None = None,
    tts_fn: Callable[..., Any] | None = None,
    ffmpeg_bin: str | None = None,
) -> dict[str, Any]:
    """Synthesizes, aligns, and persists a scene narration MP3 into shared media storage."""
    uid = int(user_id or 0)
    proj = str(project_id or "").strip()
    tag = str(scene_tag or "scene").strip()[:32]
    work_dir = make_safe_work_dir("tts", project_id=proj, entity_id=tag)
    try:
        out_mp3 = work_dir / f"narration_{uuid.uuid4().hex[:8]}.mp3"
        aligned = align_scene_narration(
            subtitles=subtitles,
            narration=narration,
            voice_id=voice_id,
            work_dir=work_dir / "cues",
            out_audio_path=out_mp3,
            tts_fn=tts_fn,
            ffmpeg_bin=ffmpeg_bin,
        )
        if not aligned.get("ok"):
            return aligned
        store = storage or get_default_storage()
        token = uuid.uuid4().hex[:8]
        if proj:
            rel_key = f"u_{uid}/projects/{proj}/tts/{tag}_{token}.mp3"
        else:
            rel_key = f"u_{uid}/tts/{tag}_{token}.mp3"
        audio_url = store.save_file(out_mp3, rel_key)
        return {**aligned, "audioUrl": audio_url, "audioPath": ""}
    except (TtsError, RuntimeError, OSError) as exc:
        return {
            "ok": False,
            "warning": f"配音合成暂不可用（{exc}），已回退为默认字幕时轴。",
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def apply_narration_to_scene(
    scene: dict[str, Any],
    *,
    scene_index: int,
    voice_id: str,
    user_id: int | None,
    project_id: str,
    beat_sec: float,
) -> tuple[bool, float, list[dict[str, Any]], str, str]:
    """Synthesizes TTS for one scene and mutates subtitles/beatCount in place when successful."""
    tts_res = synthesize_and_store_scene_narration(
        subtitles=scene.get("subtitles") or [],
        narration=str(scene.get("narration") or ""),
        voice_id=voice_id,
        user_id=user_id,
        project_id=project_id,
        scene_tag=f"s{scene_index}",
    )
    if not tts_res.get("ok"):
        return False, 0.0, [], "", str(tts_res.get("warning") or "")
    aligned_subs = tts_res.get("subtitles") or scene.get("subtitles") or []
    scene["subtitles"] = aligned_subs
    dur_sec = round(float(tts_res["durationSec"]), 3)
    scene["beatCount"] = max(4, int(round(dur_sec / beat_sec)))
    return True, dur_sec, list(tts_res.get("audioWords") or []), str(tts_res.get("audioUrl") or ""), ""

