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

## Built-in BGM Loops (Optional CC0 Overrides)

`agent-python/app/video/audio/bgm_catalog.py` (`synthesize_procedural_bgm_wav`) also checks this directory for `bgm_{mood}.wav` before falling back to the built-in NumPy multi-track DSP synthesizer. Drop any CC0 loopable 44.1 kHz 16-bit PCM WAV using one of the 15 registered `mood` slugs below to override that track:

- `bgm_boombap_vinyl.wav` / `bgm_boombap_midnight.wav` / `bgm_jazzhop_nujabes.wav` / `bgm_boombap_ny90s.wav`
- `bgm_trap_dark.wav` / `bgm_trap_velvet.wav` / `bgm_drill_uk.wav` / `bgm_gfunk_westcoast.wav` / `bgm_trap_cloud.wav`
- `bgm_cinema_cello.wav` / `bgm_zen_felt_piano.wav` / `bgm_editorial_plucks.wav`
- `bgm_warm_explainer.wav` / `bgm_tech_minimal.wav` / `bgm_data_brief.wav`
