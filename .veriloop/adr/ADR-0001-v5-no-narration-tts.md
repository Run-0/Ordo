---
id: ADR-0001
title: Video Narration TTS Policy (Superseded by Cinema V2 Audio-First Narrated Mode)
status: superseded
date: 2026-12-31
tags: ["video", "audio", "tts", "v5", "cinema-v2"]
affects:
  - "backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql"
  - "agent-python/app/video/router.py"
  - "agent-python/app/video/audio/narration_align.py"
  - "agent-python/app/video/audio/mux.py"
---

# ADR-0001: Video Narration TTS Policy (Superseded by Cinema V2)

## Historical Context (V5)
During the V5 video engine redesign (2026-12-28), narration TTS execution was temporarily discontinued in favor of silent / BGM / cinema SFX modes while preserving `'narrated'` and `audio_url`/`audio_duration_ms`/`audio_words_json` columns in PostgreSQL.

## Superseded Decision (Cinema V2, 2026-12-31)
1. Cinema V2 officially restores **audio-first `narrated` voiceover mode** powered by local `edge-tts` (`WordBoundary` word-level timing) in `agent-python/app/video/audio/narration_align.py` and ducked voice+BGM/room-tone mixing in `agent-python/app/video/audio/mux.py`.
2. All 4 audio modes (`cinema_sfx`, `beat_sync`, `narrated`, `silent`) are first-class supported modes; dual-track silent MP4 (`audioModeOverride='silent'`, optional `hideSubtitles=true`) and `.srt` export remain strictly isolated from the master track.
3. Offline/timeout TTS failures degrade gracefully with warnings rather than blocking storyboard or render workflows.
