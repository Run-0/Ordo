from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Sequence

from app.video.audio.bgm_catalog import BUILTIN_BGM_CATALOG, get_bgm_info, synthesize_procedural_bgm_wav
from app.video.audio.sfx import SFX_TYPES, synthesize_ambient_drone_wav, synthesize_sfx_wav


def resolve_ffmpeg_bin() -> str:
    env_bin = os.environ.get("FFMPEG_BIN", "").strip()
    if env_bin and Path(env_bin).exists():
        return env_bin
    found = shutil.which("ffmpeg")
    if found:
        return found
    # Fallback to bundled ffmpeg-static inside render-worker-node for local dev
    repo_root = Path(__file__).resolve().parents[4]
    candidates = [
        repo_root / "render-worker-node" / "node_modules" / "ffmpeg-static" / "ffmpeg.exe",
        repo_root / "render-worker-node" / "node_modules" / "ffmpeg-static" / "ffmpeg",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return "ffmpeg"


def _safe_finite_float(val: Any, default: float) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _fmt_srt_time(ms: int) -> str:
    safe_ms = max(0, int(round(ms)))
    hrs = safe_ms // 3_600_000
    mins = (safe_ms % 3_600_000) // 60_000
    secs = (safe_ms % 60_000) // 1_000
    rem = safe_ms % 1_000
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{rem:03d}"


def generate_srt_content(scenes: Sequence[dict[str, Any]]) -> str:
    """Builds millisecond-aligned SRT subtitles from V3 subtitles[], V2 audioWords[], or narration."""
    blocks: list[str] = []
    idx = 1
    cursor_ms = 0

    for scene in scenes:
        dur_ms = int(round(float(scene.get("durationSec") or 4.0) * 1000))
        subtitles = scene.get("subtitles") or []
        words = scene.get("audioWords") or []
        if isinstance(subtitles, list) and subtitles:
            for sub in subtitles:
                if not isinstance(sub, dict):
                    continue
                text = str(sub.get("text") or "").strip()
                if not text:
                    continue
                s_ms = max(0, int(round(_safe_finite_float(sub.get("startSec", sub.get("start", 0.0)), 0.0) * 1000)))
                if s_ms >= dur_ms:
                    continue
                e_ms = min(dur_ms, int(round(_safe_finite_float(sub.get("endSec", sub.get("end", 0.0)), 0.0) * 1000)))
                if e_ms <= s_ms:
                    e_ms = min(dur_ms, s_ms + 1500)
                blocks.append(
                    f"{idx}\n{_fmt_srt_time(cursor_ms + s_ms)} --> {_fmt_srt_time(cursor_ms + e_ms)}\n{text}\n"
                )
                idx += 1
        elif isinstance(words, list) and words:
            cur_text = ""
            cur_start = 0
            cur_end = 0
            for w in words:
                txt = str(w.get("text") or "").strip()
                if not txt:
                    continue
                s_ms = int(w.get("offsetMs", w.get("startMs", 0)))
                e_ms = s_ms + int(w.get("durationMs", 240))
                if not cur_text:
                    cur_text, cur_start, cur_end = txt, s_ms, e_ms
                elif len(cur_text) + len(txt) <= 16 and (s_ms - cur_end) < 450:
                    cur_text += txt
                    cur_end = max(cur_end, e_ms)
                else:
                    blocks.append(
                        f"{idx}\n{_fmt_srt_time(cursor_ms + cur_start)} --> {_fmt_srt_time(cursor_ms + cur_end)}\n{cur_text}\n"
                    )
                    idx += 1
                    cur_text, cur_start, cur_end = txt, s_ms, e_ms
            if cur_text:
                blocks.append(
                    f"{idx}\n{_fmt_srt_time(cursor_ms + cur_start)} --> {_fmt_srt_time(cursor_ms + min(dur_ms, cur_end + 120))}\n{cur_text}\n"
                )
                idx += 1
        else:
            caption = str(scene.get("narration") or scene.get("caption") or "").strip()
            if caption:
                blocks.append(
                    f"{idx}\n{_fmt_srt_time(cursor_ms + 80)} --> {_fmt_srt_time(cursor_ms + max(400, dur_ms - 80))}\n{caption}\n"
                )
                idx += 1
        cursor_ms += dur_ms

    return "\n".join(blocks).strip() + ("\n" if blocks else "")


def concat_scenes_lossless(clip_paths: Sequence[Path], out_video_path: Path, ffmpeg_bin: str | None = None) -> Path:
    """
    Zero-reencode lossless scene concatenation (`-c:v copy`).
    All scenes share identical HTML/FFmpeg H.264 parameters so re-muxing after single-scene edits takes < 1s.
    """
    if not clip_paths:
        raise ValueError("clip_paths 不能为空")
    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    out_video_path.parent.mkdir(parents=True, exist_ok=True)
    concat_file = out_video_path.parent / f"{out_video_path.stem}_concat.txt"
    lines = []
    for p in clip_paths:
        escaped = str(p.resolve()).replace("\\", "/").replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    cmd = [
        ff, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:v", "copy",
        "-an",
        "-movflags", "+faststart",
        str(out_video_path),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("FFmpeg 无损拼接视频超时，请重试。") from exc
    except subprocess.CalledProcessError as exc:
        err_tail = (exc.stderr or b"").decode("utf-8", errors="ignore")[-360:].strip()
        raise RuntimeError(f"FFmpeg 无损拼接视频失败 (exit={exc.returncode}): {err_tail}") from exc
    return out_video_path


def mux_final_video(
    *,
    scenes: Sequence[dict[str, Any]],
    output_mp4_path: Path,
    output_srt_path: Path,
    audio_mode: str = "cinema_sfx",
    world_preset: str = "nocturne",
    bgm_id: str | None = None,
    bgm_path: Path | None = None,
    bgm_bpm: int | None = None,
    bgm_beat_offset_ms: int = 0,
    work_dir: Path | None = None,
    ffmpeg_bin: str | None = None,
) -> dict[str, Any]:
    """
    Layer 4 final muxer:
    1. Lossless `-c:v copy` concat of all rendered scene clips.
    2. Mixes audio (`cinema_sfx`: ambient room tone + SFX; `beat_sync`: BGM + SFX;
       `narrated`: per-scene voiceover + ducked BGM/ambient + subtle SFX; `silent`: video-only).
    3. Writes millisecond-aligned SRT file.
    """
    norm_mode = str(audio_mode or "cinema_sfx").strip().lower()
    if norm_mode not in ("cinema_sfx", "beat_sync", "narrated", "silent"):
        norm_mode = "cinema_sfx"
    audio_mode = norm_mode
    ff = ffmpeg_bin or resolve_ffmpeg_bin()
    tmp = (work_dir or output_mp4_path.parent).resolve()
    tmp.mkdir(parents=True, exist_ok=True)

    if not scenes:
        raise ValueError("scenes 不能为空")
    clip_paths = [Path(s["clipPath"]) for s in scenes]
    total_duration = sum(_safe_finite_float(s.get("durationSec"), 4.0) for s in scenes)

    # 1. Generate SRT
    output_srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_content = generate_srt_content(scenes)
    output_srt_path.write_text(srt_content, encoding="utf-8")

    # 1b. Pure silent export (for Jianying / PR manual music editing): lossless video concat, no audio stream
    if str(audio_mode or "").strip().lower() == "silent":
        concat_scenes_lossless(clip_paths, output_mp4_path, ffmpeg_bin=ff)
        return {
            "outputMp4Path": str(output_mp4_path),
            "outputSrtPath": str(output_srt_path),
            "totalDurationSec": round(total_duration, 3),
            "sceneCount": len(scenes),
            "audioMode": "silent",
            "losslessVideoCopy": True,
            "silentExport": True,
        }

    # 2. Lossless video concat
    video_only = tmp / "concat_video_only.mp4"
    concat_scenes_lossless(clip_paths, video_only, ffmpeg_bin=ff)

    # 3. Prepare BGM / Ambient drone track (beat_sync defaults to first built-in drum groove if unset)
    norm_bgm_id = str(bgm_id or "").strip()
    if audio_mode == "beat_sync" and bgm_path is None and norm_bgm_id.lower() in ("none", ""):
        norm_bgm_id = str(BUILTIN_BGM_CATALOG[0]["id"])
    bgm_disabled = (bgm_path is None) and (not norm_bgm_id or norm_bgm_id.lower() in ("none", ""))
    resolved_bgm: Path | None = None
    using_ambient_drone = False
    if bgm_path and bgm_path.exists():
        resolved_bgm = bgm_path
    elif not bgm_disabled:
        bgm_meta = get_bgm_info(norm_bgm_id)
        effective_bpm = int(bgm_bpm or bgm_meta["bpm"])
        resolved_bgm = synthesize_procedural_bgm_wav(
            tmp / f"bgm_{bgm_meta['id']}_{effective_bpm}.wav",
            duration_sec=total_duration + 1.5,
            bpm=effective_bpm,
            mood=str(bgm_meta.get("mood") or "tech_minimal"),
            max_loop_bars=4 if total_duration > 20.0 else None,
        )
    elif audio_mode in ("cinema_sfx", "narrated"):
        # Ultra-subtle -28dBFS ambient room tone when no external BGM is selected
        silence_windows: list[tuple[float, float]] = []
        w_cursor = 0.0
        for sc in scenes:
            for sub in sc.get("subtitles") or []:
                if isinstance(sub, dict) and (sub.get("drawMode") == "blank" or sub.get("mode") == "center_blank"):
                    silence_windows.append((
                        w_cursor + float(sub.get("startSec", 0.0)),
                        w_cursor + float(sub.get("endSec", 0.0)),
                    ))
            w_cursor += float(sc.get("durationSec") or 4.0)
        resolved_bgm = synthesize_ambient_drone_wav(
            tmp / f"ambient_{world_preset}_{int(round(total_duration * 10))}.wav",
            duration_sec=total_duration + 0.5,
            world_preset=world_preset,
            silence_windows=silence_windows,
        )
        using_ambient_drone = True

    # 4. Collect global narration tracks (narrated mode) and global SFX events
    sfx_dir = tmp / "sfx_cache"
    global_narration: list[tuple[int, Path]] = []
    global_sfx: list[tuple[int, Path, float]] = []
    cursor_sec = 0.0
    for scene in scenes:
        if audio_mode == "narrated":
            raw_nar = str(scene.get("audioPath") or "").strip()
            if raw_nar:
                nar_p = Path(raw_nar)
                if nar_p.is_file():
                    global_narration.append((max(0, int(round(cursor_sec * 1000))), nar_p))
        for ev in scene.get("sfxEvents") or []:
            if not isinstance(ev, dict):
                continue
            raw_type = ev.get("type")
            kind = ("tick" if raw_type is None else str(raw_type)).strip().lower()
            if kind in ("silent", "none", ""):
                continue
            safe_kind = kind if kind in SFX_TYPES else "click"
            at_sec = cursor_sec + max(0.0, _safe_finite_float(ev.get("at"), 0.0))
            delay_ms = max(0, int(round(at_sec * 1000)))
            gain = max(0.05, min(0.85, _safe_finite_float(ev.get("gain"), 0.45)))
            wav = synthesize_sfx_wav(safe_kind, sfx_dir / f"{safe_kind}.wav")
            global_sfx.append((delay_ms, wav, gain))
        cursor_sec += _safe_finite_float(scene.get("durationSec"), 4.0)
    # Evenly subsample SFX events across long films instead of truncating the tail
    if len(global_sfx) > 36:
        step = (len(global_sfx) - 1) / 35.0
        global_sfx = [global_sfx[round(i * step)] for i in range(36)]

    # 5. Build FFmpeg audio mix + `-c:v copy` mux command
    inputs: list[str] = ["-i", str(video_only)]
    filter_parts: list[str] = []

    # Input #1: BGM (or silent base track if user selected "无配乐")
    offset_sec = max(0.0, (int(bgm_beat_offset_ms or 0)) / 1000.0)
    if resolved_bgm is not None:
        if offset_sec > 0.005:
            inputs.extend(["-ss", f"{offset_sec:.3f}"])
        inputs.extend(["-stream_loop", "-1", "-t", f"{total_duration:.3f}", "-i", str(resolved_bgm)])
    else:
        inputs.extend(["-f", "lavfi", "-t", f"{total_duration:.3f}", "-i", "anullsrc=r=44100:cl=stereo"])
    bgm_input_idx = 1
    next_idx = 2

    # Add per-scene narration voiceover inputs (narrated mode)
    nar_labels: list[str] = []
    for k, (delay_ms, nar_path) in enumerate(global_narration):
        inputs.extend(["-i", str(nar_path)])
        lbl = f"nar{k}"
        filter_parts.append(
            f"[{next_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.00,adelay={delay_ms}|{delay_ms}[{lbl}]"
        )
        nar_labels.append(f"[{lbl}]")
        next_idx += 1

    # Add SFX inputs
    sfx_labels: list[str] = []
    sfx_scale = 0.42 if audio_mode == "narrated" else (0.78 if audio_mode == "cinema_sfx" else 0.65)
    for k, (delay_ms, wav_path, gain) in enumerate(global_sfx):
        inputs.extend(["-i", str(wav_path)])
        lbl = f"sfx{k}"
        vol = gain * sfx_scale
        filter_parts.append(
            f"[{next_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={vol:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]"
        )
        sfx_labels.append(f"[{lbl}]")
        next_idx += 1

    # BGM ducking: narrated ducks BGM softly to 0.15 (or room tone 0.50) so voice stays crisp;
    # cinema_sfx keeps ambient drone at 1.0 (-28dBFS) or external BGM at 0.24; beat_sync drives at 0.72.
    if audio_mode == "narrated":
        bgm_vol = 0.50 if using_ambient_drone else 0.15
    else:
        bgm_vol = 1.0 if using_ambient_drone else (0.24 if audio_mode == "cinema_sfx" else 0.72)
    fade_out_st = max(0.0, total_duration - 0.45)
    bgm_fade = f",afade=t=in:st=0:d=0.18,afade=t=out:st={fade_out_st:.3f}:d=0.45" if (resolved_bgm is not None and not using_ambient_drone and total_duration > 1.2) else ""
    filter_parts.append(
        f"[{bgm_input_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={bgm_vol:.2f}{bgm_fade}[bgm_main]"
    )
    mix_inputs = ["[bgm_main]", *nar_labels, *sfx_labels]
    if len(mix_inputs) == 1:
        filter_parts.append("[bgm_main]alimiter=limit=0.95[aout]")
    else:
        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
        )

    output_mp4_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "0:v:0",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_mp4_path),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("FFmpeg 成片混音封装超时，请重试。") from exc
    except subprocess.CalledProcessError as exc:
        err_tail = (exc.stderr or b"").decode("utf-8", errors="ignore")[-360:].strip()
        raise RuntimeError(f"FFmpeg 成片混音封装失败 (exit={exc.returncode}): {err_tail}") from exc

    return {
        "outputMp4Path": str(output_mp4_path),
        "outputSrtPath": str(output_srt_path),
        "totalDurationSec": round(total_duration, 3),
        "sceneCount": len(scenes),
        "audioMode": audio_mode,
        "narrationTrackCount": len(global_narration),
        "losslessVideoCopy": True,
    }
