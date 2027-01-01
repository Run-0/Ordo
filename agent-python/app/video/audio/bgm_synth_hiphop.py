from __future__ import annotations

import math

import numpy as np

from app.video.audio.bgm_dsp_core import (
    _make_808_sub,
    _make_cello_pad,
    _make_felt_piano,
    _make_hihat,
    _make_kick,
    _make_rhodes_chord,
    _make_snare,
)
from app.video.audio.bgm_synth_stereo import (
    add_duck_hit,
    add_stereo_vinyl,
    apply_sidechain,
    apply_vocal_pocket_eq,
    make_cloud_pad_stereo,
    make_crisp_snare,
    make_drill_808_slide,
    make_funk_bass,
    make_gfunk_lead,
    make_jazz_piano_chord,
    make_jazz_piano_note,
    make_plucked_bass,
    make_shaker,
    make_vinyl_chop,
    mix_stereo_at,
    pan_mix,
    stereo_reverb,
)

EXTENDED_HIPHOP_MOODS: frozenset[str] = frozenset(
    {
        "jazzhop_nujabes",
        "boombap_ny90s",
        "drill_uk",
        "gfunk_westcoast",
        "trap_cloud",
    }
)


def _render_jazzhop_nujabes(bpm: int, n_samples: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros((n_samples, 2), dtype=np.float64)
    music = np.zeros((n_samples, 2), dtype=np.float64)
    bass = np.zeros((n_samples, 2), dtype=np.float64)
    duck = np.ones(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="boombap")
    snare = _make_snare(sr, rng, style="vinyl")
    rim = _make_snare(sr, rng, style="rim")
    hat_c = _make_hihat(sr, rng, decay=60.0, dark=True)
    hat_o = _make_hihat(sr, rng, decay=15.0, dur_s=0.22, dark=True)
    shaker = make_shaker(sr, rng)

    chords = (
        (174.61, 220.00, 261.63, 329.63, 392.00),
        (164.81, 196.00, 246.94, 293.66, 392.00),
        (146.83, 174.61, 220.00, 261.63, 329.63),
        (130.81, 164.81, 196.00, 246.94, 293.66),
    )
    walk_lines = (
        ((0.0, 87.31), (1.5, 110.00), (2.5, 130.81), (3.5, 98.00)),
        ((0.0, 82.41), (1.5, 98.00), (2.5, 123.47), (3.5, 87.31)),
        ((0.0, 73.42), (1.5, 87.31), (2.5, 110.00), (3.5, 73.42)),
        ((0.0, 65.41), (1.5, 82.41), (2.5, 98.00), (3.5, 82.41)),
    )
    motifs_b = (
        ((0.5, 659.25), (1.25, 587.33), (2.0, 523.25), (3.25, 440.00)),
        ((0.5, 587.33), (1.5, 493.88), (2.5, 523.25)),
        ((0.5, 523.25), (1.25, 440.00), (2.0, 392.00), (3.0, 440.00)),
        ((0.5, 493.88), (1.5, 523.25), (2.75, 587.33)),
    )
    swing = 0.22

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % 4
        b_section = (bar % 8) >= 4
        pan_mix(music, int(bs * sr), make_jazz_piano_chord(sr, chords[ci], beat_s * 2.3), pan=-0.22, gain=0.46)
        pan_mix(music, int((bs + beat_s * 2.5) * sr), make_jazz_piano_chord(sr, chords[ci], beat_s * 1.45), pan=-0.16, gain=0.35)
        if b_section:
            pan_mix(music, int(bs * sr), _make_rhodes_chord(sr, chords[ci], bar_s * 0.94, warmth=2100.0), pan=0.26, gain=0.20)
            for off_b, note_f in motifs_b[ci]:
                pan_mix(music, int((bs + off_b * beat_s) * sr), make_jazz_piano_note(sr, note_f, beat_s * 1.1, bright=2700.0), pan=0.22, gain=0.25)

        for off_b, bf in walk_lines[ci]:
            pan_mix(bass, int((bs + off_b * beat_s) * sr), make_plucked_bass(sr, bf, beat_s * 1.15), pan=0.0, gain=0.50)

        kicks = ((0, 0.96), (7, 0.68), (10, 0.90)) if not b_section else ((0, 0.98), (7, 0.72), (10, 0.92), (14, 0.56))
        for st, vel in kicks:
            sw = step_s * swing if (st % 2 == 1) else 0.0
            pos = int((bs + st * step_s + sw) * sr)
            pan_mix(drums, pos, kick, pan=0.0, gain=0.62 * vel)
            add_duck_hit(duck, pos, sr, depth=0.28 * vel)
        for st, vel in ((4, 0.88), (12, 0.94)):
            pan_mix(drums, int((bs + st * step_s) * sr), snare, pan=-0.04, gain=0.50 * vel)
        if bar % 4 == 3:
            pan_mix(drums, int((bs + 15 * step_s) * sr), rim, pan=0.12, gain=0.28)
        for st in range(0, 16, 2):
            sw = step_s * swing * 0.65 if (st % 4 == 2) else 0.0
            pos = int((bs + st * step_s + sw) * sr)
            pan_mix(drums, pos, hat_c, pan=-0.24, gain=0.36 if st % 4 == 0 else 0.22)
            pan_mix(drums, pos, shaker, pan=0.30, gain=0.24 if st % 4 == 2 else 0.16)
        if bar % 2 == 1:
            pan_mix(drums, int((bs + 14 * step_s) * sr), hat_o, pan=-0.22, gain=0.24)

    music = apply_vocal_pocket_eq(stereo_reverb(apply_sidechain(music, duck), sr, wet=0.26, high_cut=3200.0), sr)
    mix = music + bass * 0.92 + drums * 0.86
    add_stereo_vinyl(mix, sr, rng, level=0.011)
    return mix


def _render_boombap_ny90s(bpm: int, n_samples: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros((n_samples, 2), dtype=np.float64)
    music = np.zeros((n_samples, 2), dtype=np.float64)
    bass = np.zeros((n_samples, 2), dtype=np.float64)
    duck = np.ones(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="boombap")
    snare = make_crisp_snare(sr, rng)
    rim = _make_snare(sr, rng, style="rim")
    hat_c = _make_hihat(sr, rng, decay=66.0, dark=False)
    hat_o = _make_hihat(sr, rng, decay=16.0, dur_s=0.20, dark=False)

    chords = (
        (261.63, 311.13, 392.00, 466.16, 587.33),
        (207.65, 261.63, 311.13, 392.00),
        (174.61, 207.65, 261.63, 311.13, 392.00),
        (196.00, 246.94, 293.66, 349.23, 466.16),
    )
    roots = (65.41, 51.91, 43.65, 49.00)
    swing = 0.18

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % 4
        b_section = (bar % 8) >= 4
        pan_mix(music, int(bs * sr), make_vinyl_chop(sr, chords[ci], beat_s * 0.88), pan=-0.26, gain=0.48)
        pan_mix(music, int((bs + beat_s * 1.5) * sr), make_vinyl_chop(sr, chords[ci], beat_s * 0.65), pan=0.24, gain=0.38)
        pan_mix(music, int((bs + beat_s * 2.5) * sr), make_vinyl_chop(sr, chords[ci], beat_s * 0.95), pan=-0.18, gain=0.44)
        if b_section:
            high_stab = tuple(f * 2.0 for f in chords[ci][:3])
            pan_mix(music, int((bs + beat_s * 3.5) * sr), make_vinyl_chop(sr, high_stab, beat_s * 0.42), pan=0.30, gain=0.22)

        r = roots[ci]
        nr = roots[(ci + 1) % 4]
        pan_mix(bass, int(bs * sr), _make_808_sub(sr, r, r, beat_s * 1.35), pan=0.0, gain=0.48)
        pan_mix(bass, int((bs + beat_s * 2.5) * sr), _make_808_sub(sr, r * 1.5, r, beat_s * 0.85), pan=0.0, gain=0.40)
        pan_mix(bass, int((bs + beat_s * 3.5) * sr), _make_808_sub(sr, nr, nr, beat_s * 0.48), pan=0.0, gain=0.36)

        kicks = ((0, 1.0), (2, 0.52), (7, 0.80), (10, 0.96)) if not b_section else ((0, 1.0), (2, 0.56), (7, 0.82), (10, 0.96), (11, 0.58))
        for st, vel in kicks:
            sw = step_s * swing if (st % 2 == 1) else 0.0
            pos = int((bs + st * step_s + sw) * sr)
            pan_mix(drums, pos, kick, pan=0.0, gain=0.70 * vel)
            add_duck_hit(duck, pos, sr, depth=0.36 * vel)
        for st, vel in ((4, 0.98), (12, 1.0)):
            pan_mix(drums, int((bs + st * step_s) * sr), snare, pan=0.02, gain=0.58 * vel)
        if bar % 8 == 7:
            for st, vel in ((14, 0.45), (15, 0.62)):
                pan_mix(drums, int((bs + st * step_s) * sr), snare, pan=0.05, gain=0.48 * vel)
        elif bar % 2 == 1:
            pan_mix(drums, int((bs + 15 * step_s) * sr), rim, pan=-0.16, gain=0.28)
        for st in range(0, 16, 2):
            sw = step_s * swing * 0.55 if (st % 4 == 2) else 0.0
            pan_mix(drums, int((bs + st * step_s + sw) * sr), hat_c, pan=0.22 if st % 4 == 0 else 0.14, gain=0.38 if st % 4 == 0 else 0.24)
        if b_section:
            pan_mix(drums, int((bs + 14 * step_s) * sr), hat_o, pan=-0.24, gain=0.28)

    music = apply_vocal_pocket_eq(stereo_reverb(apply_sidechain(music, duck), sr, wet=0.20, high_cut=2900.0), sr)
    mix = music + bass * 0.94 + drums * 0.90
    add_stereo_vinyl(mix, sr, rng, level=0.015)
    return mix


def _render_drill_uk(bpm: int, n_samples: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros((n_samples, 2), dtype=np.float64)
    music = np.zeros((n_samples, 2), dtype=np.float64)
    bass = np.zeros((n_samples, 2), dtype=np.float64)
    duck = np.ones(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="trap808")
    snare = make_crisp_snare(sr, rng)
    clap = _make_snare(sr, rng, style="trap_clap")
    rim = _make_snare(sr, rng, style="rim")
    hat_c = _make_hihat(sr, rng, decay=74.0, dark=False)

    pads = (
        (130.81, 155.56, 196.00),
        (103.83, 130.81, 155.56),
        (87.31, 103.83, 130.81),
        (98.00, 123.47, 146.83),
    )
    piano_arp = (
        (523.25, 622.25, 587.33, 392.00),
        (415.30, 523.25, 466.16, 311.13),
        (349.23, 415.30, 392.00, 261.63),
        (392.00, 493.88, 466.16, 293.66),
    )
    roots = (65.41, 51.91, 43.65, 49.00)

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % 4
        b_section = (bar % 8) >= 4
        pad = _make_cello_pad(sr, pads[ci], bar_s * 0.98)
        pan_mix(music, int(bs * sr), pad, pan=-0.18, gain=0.28)
        pan_mix(music, int((bs + 0.012) * sr), pad, pan=0.18, gain=0.24)
        for idx, pf in enumerate(piano_arp[ci]):
            if not b_section and idx == 2:
                continue
            pan_mix(music, int((bs + idx * beat_s) * sr), _make_felt_piano(sr, pf, beat_s * 1.45), pan=-0.32 if idx % 2 == 0 else 0.32, gain=0.28)
        if b_section:
            pan_mix(music, int((bs + beat_s * 3.5) * sr), _make_felt_piano(sr, piano_arp[ci][1] * 2.0, beat_s * 0.9), pan=-0.26, gain=0.16)

        r = roots[ci]
        slide_1 = make_drill_808_slide(sr, ((0.0, r), (0.72, r), (0.86, r * 2.0), (1.0, r * 1.5)), beat_s * 1.85)
        pan_mix(bass, int(bs * sr), slide_1, pan=0.0, gain=0.60)
        if bar % 2 == 1 or b_section:
            slide_2 = make_drill_808_slide(sr, ((0.0, r), (0.35, r * 2.0), (0.65, r * 1.5), (1.0, roots[(ci + 1) % 4])), beat_s * 1.45)
        else:
            slide_2 = make_drill_808_slide(sr, ((0.0, r), (0.65, r), (0.88, r * 1.5), (1.0, r)), beat_s * 1.45)
        pan_mix(bass, int((bs + beat_s * 2.25) * sr), slide_2, pan=0.0, gain=0.56)

        for st, vel in ((0, 1.0), (6, 0.86), (11, 0.92)):
            pos = int((bs + st * step_s) * sr)
            pan_mix(drums, pos, kick, pan=0.0, gain=0.66 * vel)
            add_duck_hit(duck, pos, sr, depth=0.38 * vel, decay=20.0)
        pan_mix(drums, int((bs + 8 * step_s) * sr), snare, pan=0.0, gain=0.56)
        pan_mix(drums, int((bs + 8 * step_s) * sr), clap, pan=0.06, gain=0.32)
        pan_mix(drums, int((bs + 14 * step_s) * sr), snare, pan=-0.06, gain=0.48)
        if b_section:
            pan_mix(drums, int((bs + 4 * step_s) * sr), rim, pan=0.22, gain=0.28)
            pan_mix(drums, int((bs + 12 * step_s) * sr), rim, pan=-0.22, gain=0.24)

        for idx, st in enumerate((0, 3, 6, 8, 11, 14)):
            pan_mix(drums, int((bs + st * step_s) * sr), hat_c, pan=-0.26 + 0.10 * (idx % 6), gain=0.44 if st in (0, 8) else 0.30)
        for roll_step in (5.0, 15.0):
            if roll_step == 5.0 and not b_section and bar % 2 == 0:
                continue
            sub_len = step_s / 3.0
            for k in range(3):
                pan_mix(drums, int((bs + roll_step * step_s + k * sub_len) * sr), hat_c, pan=-0.30 + 0.30 * k, gain=0.22 + 0.11 * k)

    music = apply_vocal_pocket_eq(stereo_reverb(apply_sidechain(music, duck), sr, wet=0.30, high_cut=3100.0), sr)
    return music + bass * 0.96 + drums * 0.90


def _render_gfunk_westcoast(bpm: int, n_samples: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros((n_samples, 2), dtype=np.float64)
    music = np.zeros((n_samples, 2), dtype=np.float64)
    bass = np.zeros((n_samples, 2), dtype=np.float64)
    duck = np.ones(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="boombap")
    snare = _make_snare(sr, rng, style="vinyl")
    clap = _make_snare(sr, rng, style="trap_clap")
    hat_c = _make_hihat(sr, rng, decay=62.0, dark=True)
    shaker = make_shaker(sr, rng)

    chords = (
        (196.00, 233.08, 293.66, 349.23, 440.00),
        (261.63, 311.13, 392.00, 466.16, 587.33),
        (155.56, 196.00, 233.08, 293.66),
        (146.83, 185.00, 220.00, 261.63, 311.13),
    )
    bass_lines = (
        ((0.0, 98.00, 98.00), (1.5, 116.54, 116.54), (2.25, 146.83, 130.81), (3.25, 98.00, 116.54)),
        ((0.0, 65.41, 65.41), (1.5, 77.78, 77.78), (2.25, 98.00, 87.31), (3.25, 65.41, 77.78)),
        ((0.0, 77.78, 77.78), (1.5, 98.00, 98.00), (2.25, 116.54, 98.00), (3.25, 77.78, 73.42)),
        ((0.0, 73.42, 73.42), (1.5, 87.31, 98.00), (2.5, 110.00, 98.00), (3.5, 87.31, 98.00)),
    )
    swing = 0.16

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % 4
        b_section = (bar % 8) >= 4
        pan_mix(music, int(bs * sr), _make_rhodes_chord(sr, chords[ci], beat_s * 1.9, warmth=2450.0), pan=-0.24, gain=0.40)
        pan_mix(music, int((bs + beat_s * 2.5) * sr), _make_rhodes_chord(sr, chords[ci], beat_s * 1.3, warmth=2250.0), pan=0.22, gain=0.34 if b_section else 0.26)

        if ci == 2:
            lead_1 = make_gfunk_lead(sr, ((0.0, 783.99), (0.22, 932.33), (0.48, 880.00), (0.72, 783.99), (1.0, 698.46)), beat_s * 3.1)
            pan_mix(music, int((bs + beat_s * 0.5) * sr), lead_1, pan=0.20, gain=0.21 if b_section else 0.17)
        elif ci == 3:
            lead_2 = make_gfunk_lead(sr, ((0.0, 698.46), (0.25, 783.99), (0.55, 622.25), (0.82, 587.33), (1.0, 587.33)), beat_s * 2.8)
            pan_mix(music, int((bs + beat_s * 0.5) * sr), lead_2, pan=0.18, gain=0.20 if b_section else 0.16)

        for off_b, fs, fe in bass_lines[ci]:
            pan_mix(bass, int((bs + off_b * beat_s) * sr), make_funk_bass(sr, fs, fe, beat_s * 0.95), pan=0.0, gain=0.52)

        kicks = ((0, 1.0), (3, 0.52), (8, 0.88), (10, 0.78)) if not b_section else ((0, 1.0), (3, 0.56), (8, 0.90), (10, 0.82), (14, 0.48))
        for st, vel in kicks:
            sw = step_s * swing if (st % 2 == 1) else 0.0
            pos = int((bs + st * step_s + sw) * sr)
            pan_mix(drums, pos, kick, pan=0.0, gain=0.64 * vel)
            add_duck_hit(duck, pos, sr, depth=0.30 * vel)
        for st in (4, 12):
            pos = int((bs + st * step_s) * sr)
            pan_mix(drums, pos, snare, pan=-0.05, gain=0.42)
            pan_mix(drums, pos, clap, pan=0.10, gain=0.44)
        for st in range(0, 16, 2):
            sw = step_s * swing * 0.55 if (st % 4 == 2) else 0.0
            pos = int((bs + st * step_s + sw) * sr)
            pan_mix(drums, pos, hat_c, pan=-0.22, gain=0.34 if st % 4 == 0 else 0.20)
            pan_mix(drums, pos, shaker, pan=0.28, gain=0.22 if st % 4 == 2 else 0.14)

    music = apply_vocal_pocket_eq(stereo_reverb(apply_sidechain(music, duck), sr, wet=0.24, high_cut=3500.0), sr)
    return music + bass * 0.94 + drums * 0.86


def _render_trap_cloud(bpm: int, n_samples: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    beat_s = 60.0 / bpm
    step_s = beat_s * 0.25
    bar_s = beat_s * 4.0
    n_bars = max(1, int(math.ceil((n_samples / sr) / bar_s)))
    drums = np.zeros((n_samples, 2), dtype=np.float64)
    music = np.zeros((n_samples, 2), dtype=np.float64)
    bass = np.zeros((n_samples, 2), dtype=np.float64)
    duck = np.ones(n_samples, dtype=np.float64)

    kick = _make_kick(sr, style="soft")
    clap = _make_snare(sr, rng, style="trap_clap")
    rim = _make_snare(sr, rng, style="rim")
    hat_c = _make_hihat(sr, rng, decay=64.0, dark=True)

    chords = (
        (174.61, 220.00, 261.63, 329.63, 392.00),
        (196.00, 246.94, 293.66, 329.63),
        (220.00, 261.63, 329.63, 392.00, 493.88),
        (164.81, 196.00, 246.94, 293.66, 392.00),
    )
    chimes = (
        (659.25, 783.99, 523.25),
        (587.33, 659.25, 493.88),
        (783.99, 659.25, 523.25),
        (587.33, 493.88, 659.25),
    )
    roots = (43.65, 49.00, 55.00, 41.20)

    for bar in range(n_bars):
        bs = bar * bar_s
        ci = bar % 4
        b_section = (bar % 8) >= 4
        mix_stereo_at(music, int(bs * sr), make_cloud_pad_stereo(sr, chords[ci], bar_s * 1.06), gain=0.46)
        for idx, cf in enumerate(chimes[ci]):
            if not b_section and idx == 1:
                continue
            off_b = 0.5 + idx * 1.25
            pan_mix(music, int((bs + off_b * beat_s) * sr), _make_felt_piano(sr, cf, beat_s * 1.9), pan=-0.38 if idx % 2 == 0 else 0.38, gain=0.20)

        r = roots[ci]
        nr = roots[(ci + 1) % 4]
        pan_mix(bass, int(bs * sr), _make_808_sub(sr, r, r, beat_s * 2.1), pan=0.0, gain=0.52)
        pan_mix(bass, int((bs + beat_s * 2.5) * sr), _make_808_sub(sr, r, nr, beat_s * 1.45), pan=0.0, gain=0.46)

        for st, vel in ((0, 0.92), (10, 0.80)):
            pos = int((bs + st * step_s) * sr)
            pan_mix(drums, pos, kick, pan=0.0, gain=0.60 * vel)
            add_duck_hit(duck, pos, sr, depth=0.30 * vel, decay=15.0)
        pan_mix(drums, int((bs + 8 * step_s) * sr), clap, pan=0.0, gain=0.44)
        pan_mix(drums, int((bs + 8 * step_s) * sr), rim, pan=-0.10, gain=0.22)
        for st in range(0, 16, 2):
            pan_mix(drums, int((bs + st * step_s) * sr), hat_c, pan=0.24 if st % 4 == 0 else -0.18, gain=0.28 if st % 4 == 0 else 0.16)
        if b_section:
            sub_len = (beat_s * 0.5) / 3.0
            for k in range(3):
                pan_mix(drums, int((bs + 3.5 * beat_s + k * sub_len) * sr), hat_c, pan=-0.30 + 0.30 * k, gain=0.16 + 0.08 * k)

    music = apply_vocal_pocket_eq(stereo_reverb(apply_sidechain(music, duck), sr, wet=0.38, high_cut=3100.0), sr)
    drums_wet = stereo_reverb(drums, sr, wet=0.16, high_cut=4200.0)
    return music + bass * 0.92 + drums_wet * 0.84


def render_extended_hiphop_track(
    *,
    mood: str,
    bpm: int,
    n_samples: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    if mood == "jazzhop_nujabes":
        return _render_jazzhop_nujabes(bpm, n_samples, sr, rng)
    if mood == "boombap_ny90s":
        return _render_boombap_ny90s(bpm, n_samples, sr, rng)
    if mood == "drill_uk":
        return _render_drill_uk(bpm, n_samples, sr, rng)
    if mood == "gfunk_westcoast":
        return _render_gfunk_westcoast(bpm, n_samples, sr, rng)
    return _render_trap_cloud(bpm, n_samples, sr, rng)
