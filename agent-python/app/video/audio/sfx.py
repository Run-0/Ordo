from __future__ import annotations

import math
from pathlib import Path
import struct
from typing import Sequence
import wave

SFX_TYPES = ("tick", "whoosh", "thump", "chime", "pop", "click", "riser", "reveal", "bass_drop")

_SFX_DURATIONS = {
    "tick": 0.09,
    "click": 0.10,
    "pop": 0.22,
    "thump": 0.22,
    "chime": 0.26,
    "whoosh": 0.30,
    "bass_drop": 1.0,
    "riser": 1.6,
    "reveal": 1.8,
}


def synthesize_sfx_wav(sfx_type: str, out_path: Path, sample_rate: int = 44100) -> Path:
    """Deterministically synthesizes crisp UI/motion and V3 cinema event SFX WAVs."""
    kind = sfx_type if sfx_type in SFX_TYPES else "click"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.stat().st_size > 100:
        return out_path

    dur = _SFX_DURATIONS.get(kind, 0.22)
    n = int(dur * sample_rate)
    buf = bytearray(n * 2)
    rng_state = 1337
    phase = 0.0

    for i in range(n):
        t = i / sample_rate
        u = t / dur
        val = 0.0
        if kind == "tick":
            env = math.exp(-u * 14.0)
            val = math.sin(2 * math.pi * 1680 * t) * env * 0.55
        elif kind == "click":
            # Crisp metallic double-harmonic transient (2450Hz + 4120Hz, 100ms)
            env = math.exp(-u * 18.0)
            val = (
                math.sin(2 * math.pi * 2450 * t) * 0.45
                + math.sin(2 * math.pi * 4120 * t) * 0.28
            ) * env
        elif kind == "riser":
            # Smooth upward camera push/pull sweep (140Hz -> 360Hz)
            freq = 140.0 + 220.0 * (u ** 1.45)
            phase += 2 * math.pi * freq / sample_rate
            env = (math.sin(math.pi * min(1.0, u / 0.92)) ** 1.3) * (1.0 - max(0.0, (u - 0.92) / 0.08))
            val = (math.sin(phase) * 0.42 + math.sin(phase * 2.0) * 0.14) * env * 0.62
        elif kind == "reveal":
            # Warm fifth-chord harmonic bloom (440Hz + 659.25Hz + 880Hz)
            attack = min(1.0, u / 0.18)
            decay = math.exp(-max(0.0, u - 0.18) * 3.8)
            env = attack * decay
            val = (
                math.sin(2 * math.pi * 440.0 * t) * 0.34
                + math.sin(2 * math.pi * 659.25 * t) * 0.26
                + math.sin(2 * math.pi * 880.0 * t) * 0.16
            ) * env * 0.72
        elif kind == "bass_drop":
            # Deep cinematic landing sub-drop (92Hz -> 38Hz)
            freq = 38.0 + 54.0 * math.exp(-u * 4.2)
            phase += 2 * math.pi * freq / sample_rate
            attack = min(1.0, u / 0.03)
            env = attack * math.exp(-u * 3.4)
            val = (math.sin(phase) * 0.78 + math.sin(phase * 2.0) * 0.15) * env
        elif kind == "thump":
            env = math.exp(-u * 9.0)
            freq = 120.0 * math.exp(-u * 3.5) + 42.0
            val = math.sin(2 * math.pi * freq * t) * env * 0.72
        elif kind == "chime":
            env = math.exp(-u * 6.5)
            val = (math.sin(2 * math.pi * 880 * t) * 0.4 + math.sin(2 * math.pi * 1320 * t) * 0.25) * env
        elif kind == "pop":
            env = math.exp(-u * 12.0)
            freq = 280.0 + 420.0 * u
            val = math.sin(2 * math.pi * freq * t) * env * 0.55
        else:  # whoosh (filtered deterministic noise sweep)
            rng_state = (1664525 * rng_state + 1013904223) & 0xFFFFFFFF
            noise = (rng_state / 0x7FFFFFFF) - 1.0
            env = math.sin(math.pi * u) ** 1.6
            tone = math.sin(2 * math.pi * (180 + 520 * u) * t) * 0.25
            val = (noise * 0.35 + tone) * env * 0.6

        val = max(-0.95, min(0.95, val))
        struct.pack_into("<h", buf, i * 2, int(val * 32767))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_path


def synthesize_ambient_drone_wav(
    out_path: Path,
    *,
    duration_sec: float,
    world_preset: str = "nocturne",
    silence_windows: Sequence[tuple[float, float]] | None = None,
    sample_rate: int = 22050,
) -> Path:
    """
    Synthesizes an ultra-subtle (~ -28 dBFS) cinematic room-tone drone for silent cinema mode
    when no external BGM is selected, gently ducking during blank/question pause windows.
    """
    dur = max(1.0, float(duration_sec))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = int(dur * sample_rate)
    buf = bytearray(n * 2)
    is_fable = str(world_preset or "").lower() == "fable"
    # -28 dBFS ≈ 0.0398 linear; fable uses an even subtler warm room tone (~ -32 dBFS)
    base_amp = 0.024 if is_fable else 0.039
    f1, f2, f3 = (110.0, 164.81, 220.0) if is_fable else (55.0, 82.41, 110.0)
    windows = list(silence_windows or [])

    for i in range(n):
        t = i / sample_rate
        # Smooth edge fades
        fade_in = min(1.0, t / 0.5)
        fade_out = min(1.0, max(0.0, (dur - t) / 0.6))
        duck = 1.0
        for ws, we in windows:
            if ws <= t <= we:
                # Smooth duck toward quiet contemplation during question/blank pauses
                edge = min(t - ws, we - t)
                ramp = min(1.0, max(0.0, edge / 0.35))
                duck = min(duck, 1.0 - 0.78 * ramp)
        breathe = 0.85 + 0.15 * math.sin(2 * math.pi * 0.14 * t)
        val = (
            math.sin(2 * math.pi * f1 * t) * 0.55
            + math.sin(2 * math.pi * f2 * t) * 0.30
            + math.sin(2 * math.pi * f3 * t) * 0.15
        ) * base_amp * breathe * fade_in * fade_out * duck
        val = max(-0.95, min(0.95, val))
        struct.pack_into("<h", buf, i * 2, int(val * 32767))

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_path
