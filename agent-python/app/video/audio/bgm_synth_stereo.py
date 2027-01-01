from __future__ import annotations

import math

import numpy as np

from app.video.audio.bgm_dsp_core import _fft_filter, _soft_tape


def pan_mix(buf_st: np.ndarray, start: int, clip: np.ndarray, *, pan: float = 0.0, gain: float = 1.0) -> None:
    n_total = buf_st.shape[0]
    if start >= n_total or len(clip) == 0:
        return
    if start < 0:
        clip = clip[-start:]
        start = 0
    end = min(n_total, start + len(clip))
    if end <= start:
        return
    seg = clip[: end - start] * gain
    p = max(-1.0, min(1.0, float(pan)))
    ang = (p + 1.0) * (math.pi * 0.25)
    buf_st[start:end, 0] += seg * math.cos(ang)
    buf_st[start:end, 1] += seg * math.sin(ang)


def mix_stereo_at(buf_st: np.ndarray, start: int, clip_st: np.ndarray, *, gain: float = 1.0) -> None:
    n_total = buf_st.shape[0]
    if start >= n_total or clip_st.shape[0] == 0:
        return
    if start < 0:
        clip_st = clip_st[-start:, :]
        start = 0
    end = min(n_total, start + clip_st.shape[0])
    if end > start:
        buf_st[start:end, :] += clip_st[: end - start, :] * gain


def stereo_reverb(buf_st: np.ndarray, sr: int, *, wet: float = 0.24, high_cut: float = 3400.0) -> np.ndarray:
    n = buf_st.shape[0]
    out = np.zeros_like(buf_st)
    taps_l = ((0.023, 0.42), (0.043, 0.33), (0.071, 0.25), (0.109, 0.19), (0.163, 0.13), (0.227, 0.08))
    taps_r = ((0.029, 0.42), (0.053, 0.32), (0.079, 0.24), (0.127, 0.18), (0.179, 0.12), (0.241, 0.08))
    for ch, taps in ((0, taps_l), (1, taps_r)):
        src = buf_st[:, ch] * 0.72 + buf_st[:, 1 - ch] * 0.28
        acc = np.zeros(n, dtype=np.float64)
        for delay_s, amp in taps:
            d = int(round(delay_s * sr))
            if 0 < d < n:
                acc[d:] += src[:-d] * amp
        acc = _fft_filter(acc, sr, low_hz=130.0, high_hz=high_cut)
        out[:, ch] = buf_st[:, ch] * (1.0 - wet * 0.32) + acc * wet
    return out


def apply_vocal_pocket_eq(buf_st: np.ndarray, sr: int, *, dip_db: float = 2.2) -> np.ndarray:
    """Gentle mid-presence dip around 2.1 kHz on the music bus so speech cuts through cleanly."""
    n = buf_st.shape[0]
    if n < 32:
        return buf_st
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    center = 2100.0
    width = 920.0
    dip_lin = 10.0 ** (-abs(dip_db) / 20.0)
    bell = 1.0 - (1.0 - dip_lin) * np.exp(-0.5 * ((freqs - center) / width) ** 2)
    out = np.empty_like(buf_st)
    for ch in (0, 1):
        spec = np.fft.rfft(buf_st[:, ch])
        out[:, ch] = np.fft.irfft(spec * bell, n=n)
    return out


def add_stereo_vinyl(buf_st: np.ndarray, sr: int, rng: np.random.Generator, *, level: float = 0.011) -> None:
    n = buf_st.shape[0]
    for ch in (0, 1):
        hiss = _fft_filter(rng.standard_normal(n), sr, low_hz=480.0, high_hz=4000.0) * level
        pops = np.zeros(n, dtype=np.float64)
        pop_count = max(5, int((n / sr) * 5.5))
        idx = rng.integers(0, max(1, n - 4), size=pop_count)
        pops[idx] = rng.uniform(0.025, 0.07, size=pop_count) * rng.choice([-1.0, 1.0], size=pop_count)
        buf_st[:, ch] += hiss + _fft_filter(pops, sr, low_hz=1200.0, high_hz=6400.0)


def apply_sidechain(buf_st: np.ndarray, duck_env: np.ndarray) -> np.ndarray:
    return buf_st * duck_env[:, None]


def add_duck_hit(duck_env: np.ndarray, pos: int, sr: int, *, depth: float = 0.34, decay: float = 18.0) -> None:
    d_len = min(int(0.18 * sr), len(duck_env) - pos)
    if pos >= 0 and d_len > 0:
        dt = np.arange(d_len, dtype=np.float64) / sr
        duck_env[pos : pos + d_len] *= 1.0 - depth * np.exp(-dt * decay)


def make_jazz_piano_note(sr: int, freq: float, dur_s: float, *, bright: float = 3100.0) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * (1.85 / max(0.35, min(dur_s, 2.2))))
    env *= np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.05))
    hammer = np.sin(2.0 * math.pi * freq * 5.0 * t) * np.exp(-t * 48.0) * 0.14
    sig = (
        np.sin(2.0 * math.pi * freq * t) * 0.72
        + np.sin(2.0 * math.pi * freq * 2.0 * t) * 0.28 * np.exp(-t * 2.4)
        + np.sin(2.0 * math.pi * freq * 3.0 * t) * 0.13 * np.exp(-t * 4.6)
        + np.sin(2.0 * math.pi * freq * 4.0 * t) * 0.05 * np.exp(-t * 7.5)
        + hammer
    )
    return _fft_filter(sig * env, sr, low_hz=100.0, high_hz=bright)


def make_jazz_piano_chord(sr: int, freqs: tuple[float, ...], dur_s: float, *, bright: float = 2900.0) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    out = np.zeros(n, dtype=np.float64)
    for idx, f in enumerate(freqs):
        strum = int(idx * 0.013 * sr)
        m = n - strum
        if m <= 16:
            continue
        note = make_jazz_piano_note(sr, f, m / sr, bright=bright)
        out[strum : strum + len(note)] += note
    return out / max(1.0, len(freqs) * 0.68)


def make_plucked_bass(sr: int, freq: float, dur_s: float) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.009) * np.exp(-t * (2.6 / max(0.25, dur_s)))
    env *= np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.035))
    f_inst = freq * (1.0 + 0.025 * np.exp(-t * 40.0))
    phase = 2.0 * math.pi * np.cumsum(f_inst) / sr
    body = np.sin(phase) * 0.84 + np.sin(phase * 2.0) * 0.24 * np.exp(-t * 5.0) + np.sin(phase * 3.0) * 0.07 * np.exp(-t * 11.0)
    return _soft_tape(_fft_filter(body * env, sr, low_hz=36.0, high_hz=420.0), 1.25)


def make_shaker(sr: int, rng: np.random.Generator, *, dur_s: float = 0.075) -> np.ndarray:
    n = max(32, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.012) * np.exp(-t * 46.0)
    hp = _fft_filter(rng.standard_normal(n), sr, low_hz=5400.0, high_hz=11800.0)
    return hp * env * 0.26


def make_crisp_snare(sr: int, rng: np.random.Generator) -> np.ndarray:
    dur_s = 0.21
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float64) / sr
    wires = _fft_filter(rng.standard_normal(n), sr, low_hz=1100.0, high_hz=7600.0) * np.exp(-t * 26.0)
    crack = _fft_filter(rng.standard_normal(n), sr, low_hz=2200.0, high_hz=8800.0) * np.exp(-t * 72.0)
    body = np.sin(2.0 * math.pi * (196.0 + 48.0 * np.exp(-t * 55.0)) * t) * np.exp(-t * 29.0)
    return _soft_tape((wires * 0.56 + crack * 0.34 + body * 0.54) * np.minimum(1.0, t / 0.0012), 1.55)


def make_vinyl_chop(sr: int, freqs: tuple[float, ...], dur_s: float) -> np.ndarray:
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    env = np.minimum(1.0, t / 0.006) * np.exp(-t * 2.1) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.018))
    out = np.zeros(n, dtype=np.float64)
    for f in freqs:
        for det in (0.997, 1.003):
            w = 2.0 * math.pi * f * det * t
            out += np.sin(w) * 0.58 + np.sin(2.0 * w) * 0.26 + np.sin(3.0 * w) * 0.14
    out /= max(1.0, len(freqs) * 1.65)
    return _soft_tape(_fft_filter(out * env, sr, low_hz=210.0, high_hz=2350.0), 1.50)


def make_drill_808_slide(sr: int, freq_points: tuple[tuple[float, float], ...], dur_s: float) -> np.ndarray:
    """UK Drill gliding 808: freq_points = ((time_ratio, hz), ...) with tight portamento & warm grit."""
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    ratio = t / max(1e-6, dur_s)
    xp = np.array([pt[0] for pt in freq_points], dtype=np.float64)
    fp = np.array([pt[1] for pt in freq_points], dtype=np.float64)
    f = np.interp(ratio, xp, fp) + 46.0 * np.exp(-t * 52.0)
    phase = 2.0 * math.pi * np.cumsum(f) / sr
    env = np.minimum(1.0, t / 0.003) * np.exp(-t * (1.25 / max(0.3, dur_s)))
    env *= np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.025))
    sub = np.sin(phase) * 0.84 + np.sin(phase * 2.0) * 0.24 + np.sin(phase * 3.0) * 0.09
    return _soft_tape(_fft_filter(sub * env, sr, low_hz=32.0, high_hz=360.0), 1.85)


def make_funk_bass(sr: int, f_start: float, f_end: float, dur_s: float) -> np.ndarray:
    """West Coast Moog-style bouncy funk bass with resonant filter pluck."""
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    glide = np.minimum(1.0, t / min(0.045, dur_s * 0.3))
    f = f_start + (f_end - f_start) * glide
    phase = 2.0 * math.pi * np.cumsum(f) / sr
    bright_env = np.exp(-t * 14.0)
    saw_warm = (
        np.sin(phase) * 0.78
        + np.sin(phase * 2.0) * (0.28 + 0.18 * bright_env)
        + np.sin(phase * 3.0) * (0.10 + 0.18 * bright_env)
        + np.sin(phase * 4.0) * (0.10 * bright_env)
    )
    env = np.minimum(1.0, t / 0.006) * np.exp(-t * (2.2 / max(0.2, dur_s)))
    env *= np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.025))
    return _soft_tape(_fft_filter(saw_warm * env, sr, low_hz=38.0, high_hz=720.0), 1.45)


def make_gfunk_lead(sr: int, notes: tuple[tuple[float, float], ...], dur_s: float) -> np.ndarray:
    """Silky West Coast portamento whistle synth lead with soft vibrato."""
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    ratio = t / max(1e-6, dur_s)
    xp = np.array([pt[0] for pt in notes], dtype=np.float64)
    fp = np.array([pt[1] for pt in notes], dtype=np.float64)
    f_base = np.interp(ratio, xp, fp)
    vib = 1.0 + 0.006 * np.sin(2.0 * math.pi * 5.6 * t) * np.minimum(1.0, t / 0.25)
    phase = 2.0 * math.pi * np.cumsum(f_base * vib) / sr
    sig = np.sin(phase) * 0.80 + np.sin(phase * 3.0) * 0.10 - np.sin(phase * 2.0) * 0.08
    env = np.minimum(1.0, t / 0.045) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / 0.14))
    return _fft_filter(sig * env, sr, low_hz=340.0, high_hz=3400.0)


def make_cloud_pad_stereo(sr: int, freqs: tuple[float, ...], dur_s: float) -> np.ndarray:
    """Wide enveloping Cloud Trap stereo synth pad with slow breathing LFO."""
    n = max(64, int(sr * dur_s))
    t = np.arange(n, dtype=np.float64) / sr
    atk = min(0.50, dur_s * 0.24)
    rel = min(0.55, dur_s * 0.24)
    env = np.minimum(1.0, t / max(0.02, atk)) * np.minimum(1.0, np.maximum(0.0, (dur_s - t) / max(0.02, rel)))
    out = np.zeros((n, 2), dtype=np.float64)
    for ch, detunes in ((0, (0.994, 1.001, 1.006)), (1, (0.995, 0.999, 1.007))):
        acc = np.zeros(n, dtype=np.float64)
        for f in freqs:
            for d in detunes:
                w = 2.0 * math.pi * f * d * t
                acc += np.sin(w) * 0.64 + np.sin(2.0 * w) * 0.20 + np.sin(3.0 * w) * 0.08
        breath = 0.84 + 0.16 * np.sin(2.0 * math.pi * 0.35 * t + ch * 1.1)
        out[:, ch] = _fft_filter(acc * env * breath / max(1.0, len(freqs) * 2.5), sr, low_hz=110.0, high_hz=1950.0)
    return out
