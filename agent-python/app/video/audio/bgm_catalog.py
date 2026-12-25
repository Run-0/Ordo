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
        "name": "极简鼓点 · 科技律动",
        "bpm": 120,
        "beatOffsetMs": 0,
        "dropSec": 4.0,
        "mood": "tech_minimal",
        "recommendedStyle": "ordo-swiss-cinema",
    },
    {
        "id": "data-drive-128",
        "name": "利落卡点 · 动感节拍",
        "bpm": 128,
        "beatOffsetMs": 0,
        "dropSec": 3.75,
        "mood": "data_brief",
        "recommendedStyle": "ordo-data-brief",
    },
    {
        "id": "warm-study-96",
        "name": "轻盈 Lo-Fi 鼓点 · 沉静解说",
        "bpm": 96,
        "beatOffsetMs": 0,
        "dropSec": 5.0,
        "mood": "warm_explainer",
        "recommendedStyle": "ordo-paper-explainer",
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
    max_loop_bars: int | None = None,
) -> Path:
    """
    Generates a clean, royalty-free layered percussion groove WAV (zero external audio files needed;
    beat 0 starts at exactly 0.000s). Checks `audio/assets/bgm_{mood}.wav` first for optional CC0 loops.
    When `max_loop_bars` is set and duration exceeds the bar cycle, synthesizes a seamless loop
    (avoiding multi-hundred-MB Python RAM spikes on 2–3 minute films; FFmpeg loops it cleanly).
    """
    import shutil

    out_path.parent.mkdir(parents=True, exist_ok=True)
    safe_mood = str(mood or "tech_minimal").strip().lower()
    asset_override = Path(__file__).resolve().parent / "assets" / f"bgm_{safe_mood}.wav"
    if asset_override.is_file() and asset_override.stat().st_size > 100:
        shutil.copy2(asset_override, out_path)
        return out_path

    safe_bpm = max(60, min(200, int(bpm or 120)))
    beat_len = 60.0 / safe_bpm
    step_len = beat_len * 0.25  # 16th-note grid
    loop_mode = False
    synth_duration = float(duration_sec)
    if max_loop_bars is not None and max_loop_bars > 0:
        loop_cycle_sec = beat_len * 4.0 * max_loop_bars
        if synth_duration > loop_cycle_sec + 0.5:
            synth_duration = loop_cycle_sec
            loop_mode = True
    n_samples = max(sample_rate, int(math.ceil(synth_duration * sample_rate)))

    # Bass root notes per 4-beat bar (warm sub groove, no harsh square beeps)
    if safe_mood == "warm_explainer":
        bass_notes = (73.42, 82.41, 65.41, 61.74)  # D2 E2 C2 B1
        kick_steps = (0, 6, 8, 13)
        snare_steps = (4, 12)
        hat_accents = (0.28, 0.14, 0.34, 0.16)
        swing = 0.018
    elif safe_mood == "data_brief":
        bass_notes = (65.41, 77.78, 87.31, 73.42)  # C2 Eb2 F2 D2
        kick_steps = (0, 4, 8, 11, 12)
        snare_steps = (4, 12)
        hat_accents = (0.34, 0.18, 0.42, 0.20)
        swing = 0.008
    else:  # tech_minimal
        bass_notes = (55.0, 65.41, 61.74, 49.0)  # A1 C2 B1 G1
        kick_steps = (0, 6, 8, 14)
        snare_steps = (4, 12)
        hat_accents = (0.30, 0.14, 0.36, 0.16)
        swing = 0.006

    raw = [0.0] * n_samples
    rng = 20261224
    lp_bass = 0.0
    lp_snare = 0.0
    hp_hat_prev = 0.0
    hp_hat_y = 0.0
    kick_phase = 0.0
    bass_phase = 0.0
    prev_step = -1

    for i in range(n_samples):
        t = i / sample_rate
        # Deterministic LCG noise in [-1, 1]
        rng = (1664525 * rng + 1013904223) & 0xFFFFFFFF
        noise = (rng / 0x7FFFFFFF) - 1.0

        step_float = t / step_len
        step_idx = int(step_float)
        step_in_bar = step_idx % 16
        step_t = t - (step_idx * step_len)
        if step_in_bar % 2 == 1 and swing > 0:
            step_t = max(0.0, step_t - step_len * swing)
        if step_idx != prev_step:
            prev_step = step_idx
            if step_in_bar in kick_steps:
                kick_phase = 0.0

        bar_idx = (step_idx // 16) % len(bass_notes)
        beat_idx = (step_idx // 4) % 4
        bar_t = t % (beat_len * 4)

        # 1. Punchy 808 pitch-drop kick (strong on 0 & 8, softer ghost kicks elsewhere)
        kick = 0.0
        if step_in_bar in kick_steps and step_t < 0.24:
            k_vel = 1.0 if step_in_bar in (0, 8) else 0.58
            k_freq = 46.0 + 108.0 * math.exp(-step_t * 36.0)
            kick_phase += 2.0 * math.pi * k_freq / sample_rate
            k_env = math.exp(-step_t * 11.5) * min(1.0, step_t / 0.0025)
            kick = math.sin(kick_phase) * k_env * 0.62 * k_vel

        # 2. Snappy rimshot / soft snare on backbeats (2 & 4)
        snare = 0.0
        if step_in_bar in snare_steps and step_t < 0.16:
            lp_snare = lp_snare + 0.28 * (noise - lp_snare)
            s_noise = (noise - lp_snare * 0.55) * math.exp(-step_t * 28.0)
            s_body = math.sin(2.0 * math.pi * 195.0 * step_t) * math.exp(-step_t * 34.0)
            snare = (s_noise * 0.36 + s_body * 0.22) * (0.82 if safe_mood == "warm_explainer" else 1.0)

        # 3. Crisp high-passed 16th hi-hats with 4-step accent pattern
        hat_env = math.exp(-step_t * (48.0 if step_in_bar % 4 == 2 else 68.0))
        hp_hat_y = 0.72 * (hp_hat_y + noise - hp_hat_prev)
        hp_hat_prev = noise
        hat = hp_hat_y * hat_env * hat_accents[step_in_bar % 4] * 0.42

        # 4. Warm low-passed sub-bass pulse ducked slightly by kick
        b_freq = bass_notes[bar_idx]
        bass_phase += 2.0 * math.pi * b_freq / sample_rate
        raw_bass = math.sin(bass_phase) * 0.78 + math.sin(bass_phase * 2.0) * 0.20
        lp_bass = lp_bass + 0.045 * (raw_bass - lp_bass)
        duck = 1.0 - 0.55 * math.exp(-((t % beat_len) * 14.0))
        bass_env = (0.65 + 0.35 * math.sin(math.pi * min(1.0, bar_t / (beat_len * 4)))) * duck
        bass = lp_bass * bass_env * (0.28 if safe_mood != "data_brief" else 0.34)

        # Subtle chord pulse shimmer on beat 1/3 for warm_explainer only
        shimmer = 0.0
        if safe_mood == "warm_explainer" and beat_idx in (0, 2):
            bt = bar_t % (beat_len * 2)
            shimmer = (
                math.sin(2.0 * math.pi * (b_freq * 4.0) * t) * 0.04
                + math.sin(2.0 * math.pi * (b_freq * 5.0) * t) * 0.03
            ) * math.exp(-bt * 2.6)

        if loop_mode:
            fade_in = min(1.0, t / 0.01)
            fade_out = min(1.0, max(0.0, (synth_duration - t) / 0.01))
        else:
            fade_in = min(1.0, t / 0.18)
            fade_out = min(1.0, max(0.0, (synth_duration - t) / 0.42))
        raw[i] = (kick + snare + hat + bass + shimmer) * fade_in * fade_out

    # Peak normalize cleanly to -3 dBFS (0.708)
    peak = max((abs(v) for v in raw), default=1.0)
    scale = (0.708 / peak) if peak > 1e-6 else 1.0
    frames = bytearray(n_samples * 2)
    for i, v in enumerate(raw):
        sample = max(-0.95, min(0.95, v * scale))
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
