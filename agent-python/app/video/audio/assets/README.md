# Cinema SFX & Ambient Room-Tone Assets (Optional CC0 Overrides)

`agent-python/app/video/audio/sfx.py` automatically checks this directory before falling back to the built-in acoustic-modeled cinema foley synthesizer.

Drop any **CC0** 16-bit PCM WAV recordings (recommended: 44.1 kHz, peak-normalized to `-3 dBFS`) using the exact filenames below and they will immediately override the built-in fallback:

- `click.wav` (80–120ms tactile wood/mechanical click)
- `tick.wav` (70–90ms subtle tick)
- `whoosh.wav` (250–350ms soft air/paper sweep)
- `riser.wav` (1.2–1.6s smooth cinema camera push swell)
- `reveal.wav` (1.5–1.8s warm piano/harmonic reveal)
- `bass_drop.wav` (0.8–1.0s deep sub-impact landing)
- `pop.wav` / `thump.wav` / `chime.wav`
- `ambient_nocturne.wav` / `ambient_fable.wav` (loopable ~`-28 dBFS` subtle room-tone bed)
