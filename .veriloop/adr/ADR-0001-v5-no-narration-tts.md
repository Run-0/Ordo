---
id: ADR-0001
title: V5 Temporary Discontinuation of Narration TTS
status: superseded
superseded_by: ADR-0002
date: 2026-12-28
tags: ["video", "audio", "tts", "v5"]
affects:
  - "backend-java/src/main/resources/db/migration/V8__video_audio_mode_cinema_sfx.sql"
  - "agent-python/app/video/router.py"
---

# ADR-0001: V5 Temporary Discontinuation of Narration TTS

## Status
Superseded by `.veriloop/adr/ADR-0002-cinema-v2-audio-first-narrated.md`.

## Historical Decision (V5, 2026-12-28)
During the V5 video engine redesign, narration TTS execution was temporarily discontinued in favor of silent / BGM / cinema SFX modes while preserving `'narrated'` and `audio_url` / `audio_duration_ms` / `audio_words_json` columns in PostgreSQL for future re-enablement.
