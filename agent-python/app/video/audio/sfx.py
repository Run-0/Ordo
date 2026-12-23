from __future__ import annotations

import math
from pathlib import Path
import shutil
import struct
from typing import Sequence
import wave

SFX_TYPES = ("tick", "whoosh", "thump", "chime", "pop", "click", "riser", "reveal", "bass_drop")
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

_SFX_DURATIONS = {
    "tick": 0.085,
    "click": 0.10,
    "pop": 0.18,
    "thump": 0.21,
    "chime": 0.34,
    "whoosh": 0.32,
    "bass_drop": 0.96,
    "riser": 1.45,
    "reveal": 1.65,
}

# -3 dBFS peak target (10 ** (-3/20) ≈ 0.7079)
_PEAK_TARGET = 0.708


def _next_noise(state: int) -> tuple[int, float]:
    nxt = (1664525 * state + 1013904223) & 0xFFFFFFFF
    return nxt, (nxt / 0x7FFFFFFF) - 1.0


def _write_mono_wav(out_path: Path, samples: list[float], sample_rate: int, *, normalize_peak: float | None = _PEAK_TARGET) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=0.0)
    scale = (normalize_peak / peak) if (normalize_peak is not None and peak > 1e-6) else 1.0
    n = len(samples)
    buf = bytearray(n * 2)
    fade_samples = min(int(sample_rate * 0.004), max(1, n // 12))
    for i, raw in enumerate(samples):
        val = raw * scale
        if i < fade_samples:
            val *= i / fade_samples
        elif i >= n - fade_samples:
            val *= max(0.0, (n - 1 - i) / fade_samples)
        val = max(-0.95, min(0.95, val))
        struct.pack_into("<h", buf, i * 2, int(val * 32767))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_path


def _load_ambient_asset_samples(asset_path: Path, target_rate: int) -> list[float] | None:
    """Reads a 16-bit PCM mono/stereo WAV asset into normalized mono floats at target_rate."""
    try:
        with wave.open(str(asset_path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            if sw != 2 or ch not in (1, 2) or n_frames <= 0 or sr <= 0:
                return None
            raw = wf.readframes(n_frames)
        total_ints = len(raw) // 2
        unpacked = struct.unpack(f"<{total_ints}h", raw)
        if ch == 2:
            mono = [((unpacked[i] + unpacked[i + 1]) * 0.5) / 32768.0 for i in range(0, total_ints - 1, 2)]
        else:
            mono = [v / 32768.0 for v in unpacked]
        if sr == target_rate or len(mono) < 2:
            return mono
        out_len = max(1, int(round(len(mono) * (target_rate / sr))))
        ratio = (len(mono) - 1) / max(1, out_len - 1)
        resampled: list[float] = []
        for i in range(out_len):
            pos = i * ratio
            idx = int(pos)
            frac = pos - idx
            a = mono[idx]
            b = mono[min(len(mono) - 1, idx + 1)]
            resampled.append(a + (b - a) * frac)
        return resampled
    except Exception:
        return None


def synthesize_sfx_wav(sfx_type: str, out_path: Path, sample_rate: int = 44100) -> Path:
    """
    Loads real recorded CC0 WAV asset from `audio/assets/{kind}.wav` when available,
    falling back to acoustic-modeled cinema foley synthesis (peak-normalized to -3dBFS).
    """
    kind = sfx_type if sfx_type in SFX_TYPES else "click"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.stat().st_size > 100:
        return out_path

    asset_path = ASSETS_DIR / f"{kind}.wav"
    if asset_path.is_file() and asset_path.stat().st_size > 100:
        shutil.copy2(asset_path, out_path)
        return out_path

    dur = _SFX_DURATIONS.get(kind, 0.22)
    n = max(1, int(dur * sample_rate))
    samples: list[float] = [0.0] * n
    rng = 1337
    phase = 0.0
    lp = 0.0
    lp2 = 0.0
    bp_y1 = 0.0
    bp_y2 = 0.0

    for i in range(n):
        t = i / sample_rate
        u = t / dur
        rng, noise = _next_noise(rng)
        val = 0.0

        if kind == "tick":
            # Crisp mechanical/wood micro-tick: short high-passed click burst + warm resonant wood tap
            burst_env = math.exp(-t / 0.005)
            lp = lp + 0.35 * (noise - lp)
            hp_click = (noise - lp) * burst_env * 0.55
            body_env = math.exp(-t / 0.016)
            wood = (math.sin(2 * math.pi * 1240.0 * t) * 0.45 + math.sin(2 * math.pi * 2680.0 * t) * 0.22) * body_env
            val = hp_click + wood

        elif kind == "click":
            # Tactile mechanical shutter / wood-switch click (no harsh sine beep)
            trans_env = math.exp(-t / 0.006)
            lp = lp + 0.42 * (noise - lp)
            transient = (noise - lp) * trans_env * 0.72
            body_env = math.exp(-t / 0.022)
            body = (
                math.sin(2 * math.pi * 890.0 * t) * 0.42
                + math.sin(2 * math.pi * 2140.0 * t) * 0.25
                + math.sin(2 * math.pi * 3420.0 * t) * 0.12
            ) * body_env
            val = transient + body

        elif kind == "whoosh":
            # Cinema air/paper brush: resonant band-pass swept noise + faint sub-air puff
            fc = 240.0 + 1320.0 * (math.sin(math.pi * u) ** 1.35)
            w0 = 2.0 * math.pi * fc / sample_rate
            r = 0.92
            bp = (1.0 - r) * noise + 2.0 * r * math.cos(w0) * bp_y1 - (r * r) * bp_y2
            bp_y2, bp_y1 = bp_y1, bp
            lp = lp + 0.08 * (noise - lp)
            env = (math.sin(math.pi * u) ** 1.55)
            val = (bp * 1.45 + lp * 0.45) * env

        elif kind == "riser":
            # Cinema push-in swell: rising filtered air rush + warm detuned low-fifth pad
            fc = 180.0 + 1150.0 * (u ** 1.75)
            w0 = 2.0 * math.pi * fc / sample_rate
            r = 0.94
            bp = (1.0 - r) * noise + 2.0 * r * math.cos(w0) * bp_y1 - (r * r) * bp_y2
            bp_y2, bp_y1 = bp_y1, bp
            freq = 110.0 + 110.0 * (u ** 1.5)
            phase += 2.0 * math.pi * freq / sample_rate
            pad = math.sin(phase) * 0.28 + math.sin(phase * 1.498) * 0.20 + math.sin(phase * 2.004) * 0.08
            env = (u ** 1.35) * (1.0 - max(0.0, (u - 0.90) / 0.10))
            val = (bp * 0.95 + pad * 0.65) * env

        elif kind == "reveal":
            # Warm felt-piano / acoustic harmonic bloom (D4-A4-E5-F#5 soft mallet + subtle shimmer)
            attack = 1.0 - math.exp(-t / 0.032)
            decay = math.exp(-max(0.0, t - 0.02) / 0.56)
            env = attack * decay
            # Soft felt hammer transient in the first 20ms
            lp = lp + 0.15 * (noise - lp)
            hammer = lp * math.exp(-t / 0.015) * 0.22
            # Natural decaying harmonics with slight warm acoustic detune
            h1 = math.sin(2 * math.pi * 293.66 * t) * 0.36
            h2 = math.sin(2 * math.pi * 440.00 * t) * 0.28 * math.exp(-t / 0.72)
            h3 = math.sin(2 * math.pi * 588.10 * t) * 0.18 * math.exp(-t / 0.50)
            h4 = math.sin(2 * math.pi * 659.25 * t) * 0.14 * math.exp(-t / 0.42)
            h5 = math.sin(2 * math.pi * 881.20 * t) * 0.07 * math.exp(-t / 0.30)
            val = hammer + (h1 + h2 + h3 + h4 + h5) * env

        elif kind == "bass_drop":
            # Deep cinema sub-landing: punchy low-pass thump + smooth 86Hz -> 36Hz sub drop + room air
            freq = 36.0 + 50.0 * math.exp(-u * 4.5)
            phase += 2.0 * math.pi * freq / sample_rate
            attack = min(1.0, t / 0.012)
            sub_env = attack * math.exp(-u * 3.1)
            lp = lp + 0.06 * (noise - lp)
            punch = lp * math.exp(-t / 0.035) * 0.85
            sub = (math.sin(phase) * 0.78 + math.sin(phase * 2.0) * 0.14 * math.exp(-u * 5.0)) * sub_env
            val = punch + sub

        elif kind == "thump":
            # Soft muted felt-mallet thud
            freq = 46.0 + 68.0 * math.exp(-u * 4.2)
            phase += 2.0 * math.pi * freq / sample_rate
            lp = lp + 0.09 * (noise - lp)
            env = min(1.0, t / 0.006) * math.exp(-u * 6.5)
            val = (math.sin(phase) * 0.72 + lp * 0.42 * math.exp(-t / 0.025)) * env

        elif kind == "chime":
            # Delicate warm glass-bell resonance
            attack = 1.0 - math.exp(-t / 0.008)
            env = attack * math.exp(-t / 0.11)
            val = (
                math.sin(2 * math.pi * 783.99 * t) * 0.40
                + math.sin(2 * math.pi * 1174.66 * t) * 0.24 * math.exp(-t / 0.09)
                + math.sin(2 * math.pi * 1569.50 * t) * 0.12 * math.exp(-t / 0.06)
            ) * env

        else:  # pop (organic soft bubble/card pop)
            freq = 220.0 + 360.0 * (1.0 - math.exp(-u * 5.5))
            phase += 2.0 * math.pi * freq / sample_rate
            lp = lp + 0.25 * (noise - lp)
            lp2 = lp2 + 0.25 * (lp - lp2)
            env = min(1.0, t / 0.005) * math.exp(-u * 9.0)
            val = (math.sin(phase) * 0.65 + lp2 * 0.35 * math.exp(-t / 0.014)) * env

        samples[i] = val

    return _write_mono_wav(out_path, samples, sample_rate, normalize_peak=_PEAK_TARGET)


def synthesize_ambient_drone_wav(
    out_path: Path,
    *,
    duration_sec: float,
    world_preset: str = "nocturne",
    silence_windows: Sequence[tuple[float, float]] | None = None,
    sample_rate: int = 22050,
) -> Path:
    """
    Loads seamless CC0 room-tone asset (`audio/assets/ambient_{preset}.wav`) if present,
    falling back to an organic brown/pink-filtered cinema room-tone bed (~ -28dBFS, fable -32dBFS)
    that gently ducks during blank/question pause windows.
    """
    dur = max(1.0, float(duration_sec))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, int(dur * sample_rate))
    is_fable = str(world_preset or "").lower() == "fable"
    preset_key = "fable" if is_fable else "nocturne"
    windows = list(silence_windows or [])

    asset_path = ASSETS_DIR / f"ambient_{preset_key}.wav"
    asset_samples = _load_ambient_asset_samples(asset_path, sample_rate) if asset_path.is_file() else None

    # -28 dBFS ≈ 0.0398 linear; fable warm paper room tone ≈ -32 dBFS
    base_amp = 0.025 if is_fable else 0.039
    f1, f2 = (110.0, 164.81) if is_fable else (55.0, 82.41)
    samples: list[float] = [0.0] * n
    rng = 4242
    brown = 0.0
    pink = 0.0

    for i in range(n):
        t = i / sample_rate
        fade_in = min(1.0, t / 0.5)
        fade_out = min(1.0, max(0.0, (dur - t) / 0.6))
        duck = 1.0
        for ws, we in windows:
            if ws <= t <= we:
                edge = min(t - ws, we - t)
                ramp = min(1.0, max(0.0, edge / 0.35))
                duck = min(duck, 1.0 - 0.78 * ramp)

        if asset_samples:
            val = asset_samples[i % len(asset_samples)] * fade_in * fade_out * duck
        else:
            rng, white = _next_noise(rng)
            brown = brown * 0.985 + white * 0.06
            pink = pink * 0.92 + brown * 0.14
            breathe = 0.86 + 0.14 * math.sin(2.0 * math.pi * 0.12 * t)
            warm_pad = (math.sin(2.0 * math.pi * f1 * t) * 0.32 + math.sin(2.0 * math.pi * f2 * t) * 0.16)
            val = (pink * 0.72 + warm_pad * 0.28) * base_amp * breathe * fade_in * fade_out * duck
        samples[i] = val

    return _write_mono_wav(out_path, samples, sample_rate, normalize_peak=None)
