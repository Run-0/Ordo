from __future__ import annotations

import math
from pathlib import Path
import struct
import wave

SFX_TYPES = ("tick", "whoosh", "thump", "chime", "pop")


def synthesize_sfx_wav(sfx_type: str, out_path: Path, sample_rate: int = 44100) -> Path:
    """Deterministically synthesizes crisp UI/motion SFX WAVs without external binaries."""
    kind = sfx_type if sfx_type in SFX_TYPES else "tick"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.stat().st_size > 100:
        return out_path

    dur = 0.09 if kind == "tick" else (0.28 if kind == "whoosh" else (0.22 if kind == "thump" else 0.25))
    n = int(dur * sample_rate)
    buf = bytearray(n * 2)
    rng_state = 1337

    for i in range(n):
        t = i / sample_rate
        u = t / dur
        val = 0.0
        if kind == "tick":
            env = math.exp(-u * 14.0)
            val = math.sin(2 * math.pi * 1680 * t) * env * 0.55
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
