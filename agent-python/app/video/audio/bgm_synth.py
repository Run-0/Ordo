from __future__ import annotations

import math
from pathlib import Path
import wave

import numpy as np

from app.video.audio.bgm_dsp_core import (
    _add_reverb,
    _add_vinyl_bed,
    _fft_filter,
    _make_808_sub,
    _make_cello_pad,
    _make_felt_piano,
    _make_hihat,
    _make_kick,
    _make_rhodes_chord,
    _make_snare,
    _make_wood_pluck,
    _mix_at,
    _soft_tape,
)
from app.video.audio.bgm_synth_hiphop import EXTENDED_HIPHOP_MOODS, render_extended_hiphop_track


def _render_hiphop_track(
    *,
    mood: str,
    bpm: int,
    n_samples: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros(n_samples, dtype=np.float64)
    music = np.zeros(n_samples, dtype=np.float64)
    duck_env = np.ones(n_samples, dtype=np.float64)

    is_trap = mood in ("trap_dark", "trap_velvet")
    kick = _make_kick(sr, style="trap808" if is_trap else "boombap")
    snare = _make_snare(sr, rng, style="trap_clap" if is_trap else "vinyl")
    rim = _make_snare(sr, rng, style="rim")
    hat_c = _make_hihat(sr, rng, decay=68.0 if is_trap else 58.0, dark=not is_trap)
    hat_o = _make_hihat(sr, rng, decay=14.0, dur_s=0.22, dark=not is_trap)

    if mood == "boombap_vinyl":
        # Dm9 -> G13 -> Cmaj9 -> A7
        chords = (
            (293.66, 349.23, 440.00, 523.25, 659.25),
            (246.94, 329.63, 392.00, 440.00, 587.33),
            (261.63, 329.63, 392.00, 493.88, 587.33),
            (220.00, 277.18, 329.63, 392.00, 493.88),
        )
        roots = (73.42, 98.00, 65.41, 55.00)
        kick_steps = ((0, 1.0), (7, 0.72), (10, 0.92), (14, 0.55))
        snare_steps = ((4, 0.95), (12, 1.0))
        swing = 0.24
    elif mood == "boombap_midnight":
        # Fm9 -> Dbmaj7 -> Bbm9 -> C7
        chords = (
            (174.61, 207.65, 261.63, 311.13, 392.00),
            (277.18, 349.23, 415.30, 523.25),
            (233.08, 277.18, 349.23, 415.30, 523.25),
            (261.63, 329.63, 392.00, 466.16),
        )
        roots = (87.31, 69.30, 58.27, 65.41)
        kick_steps = ((0, 0.95), (6, 0.65), (10, 0.88))
        snare_steps = ((4, 0.82), (12, 0.88))
        swing = 0.28
    elif mood == "trap_dark":
        # Cm -> Ab -> Fm -> G (half-time dark trap)
        chords = (
            (261.63, 311.13, 392.00),
            (207.65, 261.63, 311.13),
            (174.61, 207.65, 261.63),
            (196.00, 246.94, 293.66),
        )
        roots = (65.41, 51.91, 43.65, 49.00)
        kick_steps = ((0, 1.0), (6, 0.86), (10, 0.90))
        snare_steps = ((8, 1.0),)
        swing = 0.0
    else:  # trap_velvet
        # Ebm9 -> Cbmaj7 -> Abm9 -> Bbm7
        chords = (
            (311.13, 369.99, 466.16, 554.37),
            (246.94, 311.13, 369.99, 466.16),
            (207.65, 246.94, 311.13, 369.99),
            (233.08, 277.18, 349.23, 415.30),
        )
        roots = (77.78, 61.74, 51.91, 58.27)
        kick_steps = ((0, 0.95), (3, 0.65), (10, 0.88))
        snare_steps = ((8, 0.92),)
        swing = 0.04

    for bar in range(n_bars):
        bar_start_s = bar * bar_s
        ci = bar % len(chords)
        root_f = roots[ci]
        next_root = roots[(ci + 1) % len(roots)]

        if is_trap:
            # Dark/velvet pad + sparse high pluck + sliding 808s
            pad = _make_cello_pad(sr, chords[ci], bar_s * 0.96) * (0.28 if mood == "trap_dark" else 0.34)
            _mix_at(music, int(bar_start_s * sr), pad)
            if mood == "trap_velvet":
                rh = _make_rhodes_chord(sr, chords[ci], beat_s * 2.4, warmth=2200.0) * 0.28
                _mix_at(music, int(bar_start_s * sr), rh)
            else:
                bell = _make_felt_piano(sr, chords[ci][-1] * 2.0, beat_s * 1.5) * 0.22
                _mix_at(music, int((bar_start_s + beat_s * 1.5) * sr), bell)
            # 808 sub hits with smooth octave/root glide on last beat
            _mix_at(music, int(bar_start_s * sr), _make_808_sub(sr, root_f, root_f, beat_s * 1.45) * 0.56)
            _mix_at(music, int((bar_start_s + beat_s * 2.5) * sr), _make_808_sub(sr, root_f, next_root, beat_s * 1.35) * 0.52)
        else:
            # Lush Rhodes chord on beat 1 and syncopated push on beat 3.5
            warmth = 2350.0 if mood == "boombap_vinyl" else 1750.0
            rh1 = _make_rhodes_chord(sr, chords[ci], beat_s * 2.4, warmth=warmth) * 0.44
            rh2 = _make_rhodes_chord(sr, chords[ci], beat_s * 1.55, warmth=warmth * 0.9) * 0.32
            _mix_at(music, int(bar_start_s * sr), rh1)
            _mix_at(music, int((bar_start_s + beat_s * 2.5) * sr), rh2)
            # Warm boom-bap bassline
            _mix_at(music, int(bar_start_s * sr), _make_808_sub(sr, root_f, root_f, beat_s * 1.6) * 0.44)
            _mix_at(music, int((bar_start_s + beat_s * 2.5) * sr), _make_808_sub(sr, root_f * 1.5, root_f * 1.5, beat_s * 0.7) * 0.34)
            _mix_at(music, int((bar_start_s + beat_s * 3.25) * sr), _make_808_sub(sr, next_root, next_root, beat_s * 0.65) * 0.36)

        # Drums
        for st, vel in kick_steps:
            sw = (step_s * swing) if (st % 2 == 1) else 0.0
            pos = int((bar_start_s + st * step_s + sw) * sr)
            _mix_at(drums, pos, kick * (0.68 * vel))
            # Subtle sidechain ducking on music bus
            d_len = min(int(0.16 * sr), n_samples - pos)
            if pos >= 0 and d_len > 0:
                dt = np.arange(d_len, dtype=np.float64) / sr
                duck_env[pos : pos + d_len] *= (1.0 - 0.34 * vel * np.exp(-dt * 18.0))

        for st, vel in snare_steps:
            pos = int((bar_start_s + st * step_s) * sr)
            _mix_at(drums, pos, snare * (0.58 * vel))
            if mood == "trap_velvet":
                _mix_at(drums, int((bar_start_s + 14 * step_s) * sr), rim * 0.28)

        # Hi-hats (Trap triplet / 32nd rolls vs Boom Bap swung 8ths)
        if is_trap:
            for st in range(0, 16, 2):
                vel = 0.46 if st % 4 == 0 else 0.30
                _mix_at(drums, int((bar_start_s + st * step_s) * sr), hat_c * vel)
            # Signature trap triplet roll on beat 2.75 & 3.75
            for roll_beat in (2.5, 3.5):
                sub_len = (beat_s * 0.5) / 3.0
                for k in range(3):
                    pos = int((bar_start_s + roll_beat * beat_s + k * sub_len) * sr)
                    _mix_at(drums, pos, hat_c * (0.22 + 0.14 * k))
            if bar % 2 == 1:
                _mix_at(drums, int((bar_start_s + 12 * step_s) * sr), hat_o * 0.34)
        else:
            for st in range(0, 16, 2):
                sw = (step_s * swing * 0.65) if (st % 4 == 2) else 0.0
                vel = 0.40 if st % 4 == 0 else 0.24
                _mix_at(drums, int((bar_start_s + st * step_s + sw) * sr), hat_c * vel)
            if bar % 2 == 1:
                _mix_at(drums, int((bar_start_s + 14 * step_s) * sr), hat_o * 0.26)

    music = _add_reverb(music * duck_env, sr, wet=0.28 if not is_trap else 0.24, high_cut=3200.0)
    mix = music + drums * (0.86 if mood != "boombap_midnight" else 0.74)
    if not is_trap:
        _add_vinyl_bed(mix, sr, rng, level=0.014 if mood == "boombap_vinyl" else 0.011)
    return mix


def _render_cinema_track(
    *,
    mood: str,
    bpm: int,
    n_samples: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    beat_s = 60.0 / bpm
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    music = np.zeros(n_samples, dtype=np.float64)
    perc = np.zeros(n_samples, dtype=np.float64)

    if mood == "zen_felt_piano":
        # Dmaj9 -> Bm7 -> Gmaj7 -> A6 (zero drums, Kyoto serene felt piano)
        arps = (
            (293.66, 369.99, 440.00, 554.37, 659.25, 440.00, 554.37, 369.99),
            (246.94, 369.99, 440.00, 587.33, 493.88, 369.99, 440.00, 293.66),
            (196.00, 293.66, 369.99, 493.88, 587.33, 493.88, 369.99, 293.66),
            (220.00, 329.63, 440.00, 554.37, 659.25, 554.37, 440.00, 329.63),
        )
        pads = ((146.83, 220.00, 277.18), (123.47, 185.00, 246.94), (196.00, 246.94, 293.66), (110.00, 164.81, 220.00))
        for bar in range(n_bars):
            bs = bar * bar_s
            ci = bar % len(arps)
            _mix_at(music, int(bs * sr), _make_cello_pad(sr, pads[ci], bar_s * 1.05) * 0.22)
            seq = arps[ci]
            for idx, f in enumerate(seq):
                if idx in (3, 7) and bar % 2 == 0:
                    continue
                pos = int((bs + idx * beat_s * 0.5) * sr)
                vel = 0.52 if idx % 2 == 0 else 0.36
                _mix_at(music, pos, _make_felt_piano(sr, f, beat_s * 2.1) * vel)
        return _add_reverb(music, sr, wet=0.38, high_cut=2900.0)

    if mood == "cinema_cello":
        # Am -> F -> Dm -> E (documentary deep cello pulse + sparse felt piano)
        chords = (
            (110.00, 164.81, 220.00, 261.63),
            (87.31, 130.81, 174.61, 220.00),
            (146.83, 220.00, 261.63, 349.23),
            (82.41, 123.47, 164.81, 207.65),
        )
        top_notes = (523.25, 440.00, 587.33, 493.88)
        soft_kick = _make_kick(sr, style="soft", dur_s=0.36)
        for bar in range(n_bars):
            bs = bar * bar_s
            ci = bar % len(chords)
            _mix_at(music, int(bs * sr), _make_cello_pad(sr, chords[ci], bar_s * 1.04) * 0.52)
            _mix_at(music, int((bs + beat_s * 1.0) * sr), _make_felt_piano(sr, top_notes[ci], beat_s * 2.4) * 0.32)
            _mix_at(music, int((bs + beat_s * 3.0) * sr), _make_felt_piano(sr, top_notes[ci] * 0.75, beat_s * 1.8) * 0.24)
            # Heartbeat pulse
            _mix_at(perc, int(bs * sr), soft_kick * 0.42)
            _mix_at(perc, int((bs + beat_s * 2.0) * sr), soft_kick * 0.32)
        return _add_reverb(music, sr, wet=0.36, high_cut=2600.0) + perc

    # editorial_plucks (Vox / Monocle crisp marimba groove)
    patterns = (
        (261.63, 329.63, 392.00, 523.25, 392.00, 329.63, 440.00, 392.00),
        (196.00, 246.94, 293.66, 392.00, 293.66, 246.94, 329.63, 293.66),
        (220.00, 261.63, 329.63, 440.00, 329.63, 261.63, 392.00, 329.63),
        (174.61, 220.00, 261.63, 349.23, 261.63, 220.00, 329.63, 261.63),
    )
    roots = (65.41, 98.00, 55.00, 87.31)
    soft_kick = _make_kick(sr, style="soft")
    rim = _make_snare(sr, rng, style="rim")
    hat = _make_hihat(sr, rng, decay=75.0, dark=True)
    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % len(patterns)
        for idx, f in enumerate(patterns[ci]):
            vel = 0.56 if idx % 2 == 0 else 0.38
            _mix_at(music, int((bs + idx * beat_s * 0.5) * sr), _make_wood_pluck(sr, f, 0.34) * vel)
        _mix_at(music, int(bs * sr), _make_808_sub(sr, roots[ci], roots[ci], beat_s * 1.8) * 0.32)
        _mix_at(music, int((bs + beat_s * 2.0) * sr), _make_808_sub(sr, roots[ci], roots[ci], beat_s * 1.8) * 0.28)
        for b in (0.0, 2.0):
            _mix_at(perc, int((bs + b * beat_s) * sr), soft_kick * 0.45)
        for b in (1.0, 3.0):
            _mix_at(perc, int((bs + b * beat_s) * sr), rim * 0.42)
        for st in range(0, 8):
            _mix_at(perc, int((bs + st * beat_s * 0.5) * sr), hat * (0.24 if st % 2 == 0 else 0.14))
    return _add_reverb(music, sr, wet=0.22, high_cut=4000.0) + perc


def _render_classic_upgraded_track(
    *,
    mood: str,
    bpm: int,
    n_samples: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros(n_samples, dtype=np.float64)
    music = np.zeros(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="soft" if mood == "warm_explainer" else "boombap")
    snare = _make_snare(sr, rng, style="vinyl" if mood == "warm_explainer" else "rim")
    hat = _make_hihat(sr, rng, decay=64.0, dark=mood == "warm_explainer")

    if mood == "warm_explainer":
        chords = (
            (293.66, 349.23, 440.00, 523.25),
            (246.94, 329.63, 392.00, 440.00),
            (261.63, 329.63, 392.00, 493.88),
            (220.00, 261.63, 329.63, 392.00),
        )
        roots = (73.42, 82.41, 65.41, 55.00)
        kick_steps = ((0, 0.90), (6, 0.58), (8, 0.85), (13, 0.52))
    elif mood == "data_brief":
        chords = (
            (261.63, 311.13, 392.00),
            (311.13, 392.00, 466.16),
            (349.23, 415.30, 523.25),
            (293.66, 349.23, 440.00),
        )
        roots = (65.41, 77.78, 87.31, 73.42)
        kick_steps = ((0, 1.0), (4, 0.72), (8, 0.95), (11, 0.65), (12, 0.82))
    else:  # tech_minimal
        chords = (
            (220.00, 261.63, 329.63, 392.00),
            (174.61, 220.00, 261.63, 329.63),
            (196.00, 246.94, 293.66, 329.63),
            (164.81, 196.00, 246.94, 293.66),
        )
        roots = (55.00, 65.41, 61.74, 49.00)
        kick_steps = ((0, 0.95), (6, 0.60), (8, 0.90), (14, 0.58))

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % len(chords)
        if mood == "warm_explainer":
            _mix_at(music, int(bs * sr), _make_rhodes_chord(sr, chords[ci], beat_s * 3.8, warmth=2200.0) * 0.42)
        else:
            for idx in range(4):
                f = chords[ci][idx % len(chords[ci])]
                _mix_at(music, int((bs + idx * beat_s) * sr), _make_wood_pluck(sr, f, 0.30) * 0.34)
                _mix_at(music, int((bs + (idx + 0.5) * beat_s) * sr), _make_wood_pluck(sr, f * 1.5, 0.20) * 0.18)
        _mix_at(music, int(bs * sr), _make_808_sub(sr, roots[ci], roots[ci], beat_s * 1.9) * 0.38)
        _mix_at(music, int((bs + beat_s * 2.0) * sr), _make_808_sub(sr, roots[ci], roots[ci], beat_s * 1.9) * 0.34)
        for st, vel in kick_steps:
            _mix_at(drums, int((bs + st * step_s) * sr), kick * (0.62 * vel))
        for st in (4, 12):
            _mix_at(drums, int((bs + st * step_s) * sr), snare * 0.52)
        for st in range(0, 16, 2):
            _mix_at(drums, int((bs + st * step_s) * sr), hat * (0.34 if st % 4 == 0 else 0.18))

    music = _add_reverb(music, sr, wet=0.24, high_cut=3400.0)
    mix = music + drums * 0.85
    if mood == "warm_explainer":
        _add_vinyl_bed(mix, sr, rng, level=0.010)
    return mix


def _mono_to_stereo_wide(mono: np.ndarray, sr: int) -> np.ndarray:
    """Keeps low sub (<180Hz) dead center while giving mids/highs subtle phase-safe stereo width."""
    n = len(mono)
    low = _fft_filter(mono, sr, high_hz=180.0)
    high = mono - low
    delay = max(1, int(round(0.009 * sr)))
    shifted = np.zeros(n, dtype=np.float64)
    if delay < n:
        shifted[delay:] = high[:-delay]
    side = _fft_filter(high - shifted, sr, low_hz=240.0, high_hz=4800.0) * 0.24
    out = np.empty((n, 2), dtype=np.float64)
    out[:, 0] = low + high + side
    out[:, 1] = low + high - side
    return out


def render_bgm_wav(
    out_path: Path,
    *,
    duration_sec: float,
    bpm: int = 120,
    mood: str = "tech_minimal",
    sample_rate: int = 44100,
    max_loop_bars: int | None = None,
) -> Path:
    safe_mood = str(mood or "tech_minimal").strip().lower()
    safe_bpm = max(60, min(200, int(bpm or 120)))
    beat_s = 60.0 / safe_bpm
    loop_mode = False
    synth_duration = float(duration_sec)
    if max_loop_bars is not None and max_loop_bars > 0:
        loop_cycle_sec = beat_s * 4.0 * max_loop_bars
        if synth_duration > loop_cycle_sec + 0.5:
            synth_duration = loop_cycle_sec
            loop_mode = True
    n_samples = max(sample_rate, int(math.ceil(synth_duration * sample_rate)))

    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(safe_mood)) + safe_bpm * 31
    rng = np.random.default_rng(seed)

    if safe_mood in EXTENDED_HIPHOP_MOODS:
        mix_st = render_extended_hiphop_track(mood=safe_mood, bpm=safe_bpm, n_samples=n_samples, sr=sample_rate, rng=rng)
    elif safe_mood in ("boombap_vinyl", "boombap_midnight", "trap_dark", "trap_velvet"):
        mix_st = _mono_to_stereo_wide(_render_hiphop_track(mood=safe_mood, bpm=safe_bpm, n_samples=n_samples, sr=sample_rate, rng=rng), sample_rate)
    elif safe_mood in ("cinema_cello", "zen_felt_piano", "editorial_plucks"):
        mix_st = _mono_to_stereo_wide(_render_cinema_track(mood=safe_mood, bpm=safe_bpm, n_samples=n_samples, sr=sample_rate, rng=rng), sample_rate)
    else:
        mix_st = _mono_to_stereo_wide(_render_classic_upgraded_track(mood=safe_mood, bpm=safe_bpm, n_samples=n_samples, sr=sample_rate, rng=rng), sample_rate)

    # Clean fade-in / fade-out & peak normalization to -3 dBFS (true stereo 2-ch PCM)
    t = np.arange(n_samples, dtype=np.float64) / sample_rate
    if loop_mode:
        fade = np.minimum(1.0, t / 0.012) * np.minimum(1.0, np.maximum(0.0, (synth_duration - t) / 0.012))
    else:
        fade = np.minimum(1.0, t / 0.14) * np.minimum(1.0, np.maximum(0.0, (synth_duration - t) / 0.38))
    mix_st = _soft_tape(mix_st * fade[:, None], 1.15)
    peak = float(np.max(np.abs(mix_st))) if n_samples else 1.0
    if peak > 1e-6:
        mix_st = mix_st * (0.708 / peak)
    pcm = np.clip(mix_st, -0.96, 0.96)
    pcm_i16 = (pcm * 32767.0).astype("<i2")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_i16.tobytes())
    return out_path
