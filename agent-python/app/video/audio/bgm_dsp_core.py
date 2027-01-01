from __future__ import annotations

import math

import numpy as np


def _fft_filter(x: np.ndarray, sr: int, *, low_hz: float | None = None, high_hz: float | None = None) -> np.ndarray:
    n = len(x)
    if n < 16:
        return x
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    gain = np.ones_like(freqs)
    if high_hz is not None and high_hz > 20.0:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / float(high_hz)) ** 4)
    if low_hz is not None and low_hz > 5.0:
        safe_f = np.maximum(freqs, 1e-3)
        gain *= 1.0 / np.sqrt(1.0 + (float(low_hz) / safe_f) ** 4)
        gain[0] = 0.0
    return np.fft.irfft(spec * gain, n=n).astype(np.float64)


def _soft_tape(x: np.ndarray, drive: float = 1.25) -> np.ndarray:
    d = max(0.5, float(drive))
    return np.tanh(x * d) / math.tanh(d)


def _add_reverb(x: np.ndarray, sr: int, *, wet: float = 0.22, high_cut: float = 3400.0) -> np.ndarray:
    n = len(x)
    taps = ((0.029, 0.42), (0.047, 0.34), (0.073, 0.26), (0.113, 0.20), (0.167, 0.14), (0.233, 0.09))
    acc = np.zeros(n, dtype=np.float64)
    for delay_s, amp in taps:
        d = int(round(delay_s * sr))
        if 0 < d < n:
            acc[d:] += x[:-d] * amp
    acc = _fft_filter(acc, sr, low_hz=120.0, high_hz=high_cut)
    return x * (1.0 - wet * 0.35) + acc * wet


def _mix_at(buf: np.ndarray, start: int, clip: np.ndarray) -> None:
    if start >= len(buf) or len(clip) == 0:
        return
    if start < 0:
        clip = clip[-start:]
        start = 0
    end = min(len(buf), start + len(clip))
    if end > start:
        buf[start:end] += clip[: end - start]


def _make_kick(sr: int, *, style: str = "boombap", dur_s: float = 0.32) -> np.ndarray:
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float64) / sr
    if style == "trap808":
        f = 42.0 + 135.0 * np.exp(-t * 48.0)
        phase = 2.0 * math.pi * np.cumsum(f) / sr
        env = np.exp(-t * 9.5) * np.minimum(1.0, t / 0.002)
        click = np.sin(2.0 * math.pi * 920.0 * t) * np.exp(-t * 140.0) * 0.28
        return _soft_tape((np.sin(phase) * 0.92 + click) * env, 1.55)
    if style == "soft":
        f = 48.0 + 78.0 * np.exp(-t * 32.0)
        phase = 2.0 * math.pi * np.cumsum(f) / sr
        env = np.exp(-t * 11.0) * np.minimum(1.0, t / 0.003)
        return _soft_tape(np.sin(phase) * env * 0.85, 1.2)
    # boombap / classic punchy kick
    f = 46.0 + 112.0 * np.exp(-t * 40.0)
    phase = 2.0 * math.pi * np.cumsum(f) / sr
    env = np.exp(-t * 12.5) * np.minimum(1.0, t / 0.0022)
    thump = np.sin(2.0 * math.pi * 180.0 * t) * np.exp(-t * 65.0) * 0.22
    return _soft_tape((np.sin(phase) * 0.9 + thump) * env, 1.45)


def _make_snare(sr: int, rng: np.random.Generator, *, style: str = "vinyl") -> np.ndarray:
    dur_s = 0.22 if style != "rim" else 0.10
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float64) / sr
    noise = rng.standard_normal(n)
    if style == "trap_clap":
        env = np.zeros(n, dtype=np.float64)
        for off_s, amp in ((0.0, 0.7), (0.008, 0.85), (0.016, 1.0)):
            dt = np.maximum(0.0, t - off_s)
            mask = t >= off_s
            env[mask] += amp * np.exp(-dt[mask] * 34.0) * np.minimum(1.0, dt[mask] / 0.001)
        bp = _fft_filter(noise, sr, low_hz=900.0, high_hz=6800.0)
        return _soft_tape(bp * env * 0.55, 1.35)
    if style == "rim":
        body = (np.sin(2.0 * math.pi * 410.0 * t) * 0.65 + np.sin(2.0 * math.pi * 830.0 * t) * 0.35) * np.exp(-t * 68.0)
        snap = _fft_filter(noise, sr, low_hz=1400.0, high_hz=6200.0) * np.exp(-t * 85.0) * 0.35
        return _soft_tape(body + snap, 1.2)
    # dusty vinyl boom-bap snare
    bp = _fft_filter(noise, sr, low_hz=650.0, high_hz=5200.0) * np.exp(-t * 24.0)
    body = np.sin(2.0 * math.pi * (188.0 + 30.0 * np.exp(-t * 45.0)) * t) * np.exp(-t * 28.0)
    return _soft_tape((bp * 0.58 + body * 0.48) * np.minimum(1.0, t / 0.0015), 1.4)


def _make_hihat(sr: int, rng: np.random.Generator, *, decay: float = 55.0, dur_s: float = 0.09, dark: bool = False) -> np.ndarray:
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float64) / sr
    noise = rng.standard_normal(n)
    hp = _fft_filter(noise, sr, low_hz=5200.0 if dark else 6800.0, high_hz=10500.0 if dark else 14500.0)
    env = np.exp(-t * decay) * np.minimum(1.0, t / 0.001)
    return hp * env * 0.34


def _make_rhodes_chord(sr: int, freqs: tuple[float, ...], dur_s: float, *, warmth: float = 2500.0) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    out = np.zeros(n, dtype=np.float64)
    for idx, f in enumerate(freqs):
        strum = int(idx * 0.011 * sr)
        m = n - strum
        if m <= 16:
            continue
        t = np.arange(m, dtype=np.float64) / sr
        env = np.minimum(1.0, t / 0.012) * np.exp(-t * (1.25 / max(0.4, dur_s))) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.06))
        tine_mod = np.sin(2.0 * math.pi * f * 7.0 * t) * np.exp(-t * 26.0) * 0.35
        voice = (
            np.sin(2.0 * math.pi * f * t + tine_mod) * 0.72
            + np.sin(2.0 * math.pi * f * 2.0 * t) * 0.22 * np.exp(-t * 2.2)
            + np.sin(2.0 * math.pi * f * 3.0 * t) * 0.08 * np.exp(-t * 4.5)
        )
        trem = 0.90 + 0.10 * np.sin(2.0 * math.pi * 4.2 * t + idx * 0.7)
        out[strum:] += voice * env * trem
    out /= max(1.0, len(freqs) * 0.72)
    return _fft_filter(out, sr, low_hz=110.0, high_hz=warmth)


def _make_felt_piano(sr: int, freq: float, dur_s: float) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.018) * np.exp(-t * 1.45) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.08))
    sig = (
        np.sin(2.0 * math.pi * freq * t) * 0.76
        + np.sin(2.0 * math.pi * freq * 2.0 * t) * 0.26 * np.exp(-t * 2.8)
        + np.sin(2.0 * math.pi * freq * 3.0 * t) * 0.10 * np.exp(-t * 5.2)
        + np.sin(2.0 * math.pi * freq * 4.0 * t) * 0.04 * np.exp(-t * 8.0)
    )
    return _fft_filter(sig * env, sr, low_hz=90.0, high_hz=2100.0)


def _make_cello_pad(sr: int, freqs: tuple[float, ...], dur_s: float) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    atk = min(0.55, dur_s * 0.28)
    rel = min(0.65, dur_s * 0.30)
    env = np.minimum(1.0, t / max(0.02, atk)) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / max(0.02, rel)))
    out = np.zeros(n, dtype=np.float64)
    for f in freqs:
        for det in (0.9965, 1.0, 1.0035):
            w = 2.0 * math.pi * f * det * t
            # Warm bowed harmonic series (soft sawtooth rolloff)
            out += (np.sin(w) * 0.60 + np.sin(2.0 * w) * 0.25 + np.sin(3.0 * w) * 0.12 + np.sin(4.0 * w) * 0.06)
    out /= max(1.0, len(freqs) * 2.6)
    breath = 0.86 + 0.14 * np.sin(2.0 * math.pi * (0.28) * t)
    return _fft_filter(out * env * breath, sr, low_hz=70.0, high_hz=1150.0)


def _make_wood_pluck(sr: int, freq: float, dur_s: float = 0.36) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.004) * np.exp(-t * 8.5)
    overtone = np.sin(2.0 * math.pi * freq * 3.98 * t) * np.exp(-t * 36.0) * 0.32
    sig = (np.sin(2.0 * math.pi * freq * t) * 0.78 + np.sin(2.0 * math.pi * freq * 2.0 * t) * 0.18 * np.exp(-t * 14.0) + overtone)
    return _fft_filter(sig * env, sr, low_hz=140.0, high_hz=3800.0)


def _make_808_sub(sr: int, freq_start: float, freq_end: float, dur_s: float) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    glide_t = min(0.08, dur_s * 0.25)
    ratio = np.minimum(1.0, t / max(0.005, glide_t))
    f = freq_start + (freq_end - freq_start) * ratio + 38.0 * np.exp(-t * 44.0)
    phase = 2.0 * math.pi * np.cumsum(f) / sr
    env = np.minimum(1.0, t / 0.004) * np.exp(-t * (1.8 / max(0.3, dur_s))) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.03))
    sub = np.sin(phase) * 0.88 + np.sin(phase * 2.0) * 0.20
    return _soft_tape(sub * env, 1.55)


def _add_vinyl_bed(buf: np.ndarray, sr: int, rng: np.random.Generator, level: float = 0.015) -> None:
    n = len(buf)
    hiss = _fft_filter(rng.standard_normal(n), sr, low_hz=450.0, high_hz=4200.0) * level
    pops = np.zeros(n, dtype=np.float64)
    pop_count = max(6, int((n / sr) * 7))
    indices = rng.integers(0, max(1, n - 4), size=pop_count)
    pops[indices] = rng.uniform(0.035, 0.09, size=pop_count) * rng.choice([-1.0, 1.0], size=pop_count)
    buf += hiss + _fft_filter(pops, sr, low_hz=1200.0, high_hz=6800.0)
