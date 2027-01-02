---
id: ADR-0002
title: Cinema V2 Audio-First Narrated, Silent Dual-Track & Ducking Policy
status: accepted
supersedes: ADR-0001
date: 2026-12-31
tags: ["video", "audio", "tts", "cinema-v2"]
affects:
  - "backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql"
  - "agent-python/app/video/router.py"
  - "agent-python/app/video/audio/narration_align.py"
  - "agent-python/app/video/audio/mux.py"
  - "agent-python/app/tts/edge_tts_service.py"
---

# ADR-0002: Cinema V2 Audio-First Narrated & Dual-Track Export Policy

## Context
Supersedes `.veriloop/adr/ADR-0001-v5-no-narration-tts.md`. Creators needed narrated explainer videos with word-aligned subtitles and ducked background music without losing silent/SRT dual-track export isolation.

## Decision
1. Officially support **audio-first `narrated` voiceover mode** powered by local `edge-tts` (`WordBoundary` word-level timing) in `agent-python/app/video/audio/narration_align.py` and ducked voice + BGM/room-tone mixing in `agent-python/app/video/audio/mux.py`.
2. Support all 4 first-class audio modes (`cinema_sfx`, `beat_sync`, `narrated`, `silent`) backed by Flyway `V8` & `V15`; dual-track silent MP4 (`audioModeOverride='silent'`, optional `hideSubtitles=true`) and `.srt` export write isolated files and must never overwrite or silently fall back to the master track.
3. Offline or timed-out TTS calls degrade gracefully with explicit warnings rather than blocking storyboard or render workflows.
