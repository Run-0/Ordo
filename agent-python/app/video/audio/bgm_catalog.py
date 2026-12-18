from __future__ import annotations

import math
from pathlib import Path
import struct
import subprocess
from typing import Any
import wave

BUILTIN_BGM_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "pulse-minimal-120",
        "name": "极简脉冲 · 科技节奏",
        "bpm": 120,
        "beatOffsetMs": 0,
        "dropSec": 4.0,
        "mood": "tech_minimal",
        "recommendedStyle": "ordo-swiss-cinema",
    },
    {
        "id": "warm-study-96",
        "name": "暖调书房 · 轻盈科普",
        "bpm": 96,
        "beatOffsetMs": 0,
        "dropSec": 5.0,
        "mood": "warm_explainer",
        "recommendedStyle": "ordo-paper-explainer",
    },
    {
        "id": "data-drive-128",
        "name": "数据推进 · 利落卡点",
        "bpm": 128,
        "beatOffsetMs": 0,
        "dropSec": 3.75,
        "mood": "data_brief",
        "recommendedStyle": "ordo-data-brief",
    },
)

BGM_BY_ID: dict[str, dict[str, Any]] = {b["id"]: b for b in BUILTIN_BGM_CATALOG}


def get_bgm_info(bgm_id: str | None) -> dict[str, Any]:
    return BGM_BY_ID.get(str(bgm_id or "").strip(), BUILTIN_BGM_CATALOG[0])


def compute_scene_beats(duration_sec: float, bpm: int = 120, beat_offset_ms: int = 0) -> list[float]:
    safe_bpm = max(40, min(240, int(bpm or 120)))
    step = 60.0 / safe_bpm
    offset_sec = (int(beat_offset_ms or 0)) / 1000.0
    first = offset_sec % step
    if first < 0:
        first += step
    beats: list[float] = []
    t = first
    while t <= duration_sec + 1e-6:
        beats.append(round(t, 4))
        t += step
    return beats or [0.0]


def synthesize_procedural_bgm_wav(
    out_path: Path,
    *,
    duration_sec: float,
    bpm: int = 120,
    mood: str = "tech_minimal",
    sample_rate: int = 44100,
) -> Path:
    """
    Generates a clean, royalty-free procedural pulse BGM track with exact BPM grid
    (zero external audio files needed; beat 0 starts at exactly 0.000s).
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(sample_rate, int(math.ceil(duration_sec * sample_rate)))
    beat_len = 60.0 / max(60, min(200, bpm))
    base_freq = 110.0 if mood == "tech_minimal" else (146.83 if mood == "warm_explainer" else 130.81)
    chord_ratios = (1.0, 1.25, 1.5, 1.875) if mood == "warm_explainer" else (1.0, 1.5, 2.0, 1.2)

    frames = bytearray(n_samples * 2)
    for i in range(n_samples):
        t = i / sample_rate
        beat_pos = (t % beat_len) / beat_len
        bar_idx = int(t / (beat_len * 4)) % len(chord_ratios)
        sub_pos = (t % (beat_len * 0.5)) / (beat_len * 0.5)

        # Warm soft kick on every beat
        kick_env = math.exp(-beat_pos * 14.0)
        kick_freq = 52.0 + 70.0 * math.exp(-beat_pos * 28.0)
        kick = math.sin(2.0 * math.pi * kick_freq * (beat_pos * beat_len)) * kick_env * 0.34

        # Subtle eighth-note pulse pluck
        pluck_env = math.exp(-sub_pos * 10.0)
        note_f = base_freq * chord_ratios[bar_idx]
        pluck = (
            math.sin(2.0 * math.pi * note_f * t) * 0.16
            + math.sin(2.0 * math.pi * (note_f * 2.0) * t) * 0.06
        ) * pluck_env

        # Soft ambient pad
        pad = math.sin(2.0 * math.pi * (note_f * 0.5) * t) * 0.09

        # Gentle fade-in / fade-out
        fade_in = min(1.0, t / 0.25)
        fade_out = min(1.0, max(0.0, (duration_sec - t) / 0.45))
        sample = max(-0.95, min(0.95, (kick + pluck + pad) * fade_in * fade_out))
        struct.pack_into("<h", frames, i * 2, int(sample * 32767))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return out_path


def analyze_bgm_beats(audio_path: Path, ffmpeg_bin: str = "ffmpeg") -> dict[str, Any]:
    """
    Auto-detects BPM and downbeat offset (beat_offset_ms) for user-uploaded BGM.
    Uses librosa if installed; otherwise runs lightweight FFmpeg PCM onset autocorrelation.
    """
    try:
        import librosa  # type: ignore

        y, sr = librosa.load(str(audio_path), sr=22050, mono=True, duration=45.0)
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        bpm_val = int(round(float(tempo[0] if hasattr(tempo, "__len__") else tempo)))
        beat_times = librosa.frames_to_time(beat_frames, sr=sr)
        offset_ms = int(round(float(beat_times[0]) * 1000)) if len(beat_times) > 0 else 0
        return {
            "bpm": max(60, min(200, bpm_val or 120)),
            "beatOffsetMs": max(0, offset_ms),
            "detector": "librosa",
        }
    except Exception:
        pass

    # Pure-Python fallback via FFmpeg PCM mono 8kHz energy envelope
    cmd = [
        ffmpeg_bin,
        "-v", "error",
        "-i", str(audio_path),
        "-t", "30",
        "-ac", "1",
        "-ar", "8000",
        "-f", "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=15, check=True)
        pcm = proc.stdout
        if len(pcm) < 3200:
            return {"bpm": 120, "beatOffsetMs": 0, "detector": "fallback_default"}
        samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
        hop = 160  # 20ms frames -> 50 Hz envelope
        energies = []
        for i in range(0, len(samples) - hop, hop):
            frame = samples[i : i + hop]
            e = sum(abs(x) for x in frame) / hop
            energies.append(e)
        onsets = [max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))]
        # Find first strong onset -> beat_offset_ms
        peak_val = max(onsets) if onsets else 0.0
        first_idx = next((i for i, v in enumerate(onsets) if v >= peak_val * 0.35), 0)
        offset_ms = first_idx * 20

        # Autocorrelation over 70..170 BPM (lags 18..43 frames at 50Hz)
        best_lag = 25  # 120 BPM
        best_score = -1.0
        n = len(onsets)
        for lag in range(18, min(44, n // 2)):
            score = sum(onsets[i] * onsets[i + lag] for i in range(n - lag))
            if score > best_score:
                best_score = score
                best_lag = lag
        bpm = max(60, min(200, round(60.0 / (best_lag * 0.02))))
        return {"bpm": int(bpm), "beatOffsetMs": int(offset_ms), "detector": "pcm_onset"}
    except Exception:
        return {"bpm": 120, "beatOffsetMs": 0, "detector": "fallback_default"}
