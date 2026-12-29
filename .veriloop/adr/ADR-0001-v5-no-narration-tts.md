---
id: ADR-0001
title: V5 Video Engine Intentionally Discontinues Narration TTS
status: accepted
date: 2026-12-28
tags: ["video", "audio", "tts", "v5"]
affects:
  - "backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql"
  - "agent-python/app/video/router.py"
  - "agent-python/app/video/audio/mux.py"
---

# ADR-0001: V5 Video Engine Intentionally Discontinues Narration TTS

## Context
Earlier iterations of Ordo v2 included voiceover narration TTS fields alongside BGM and cinema SFX modes. During the V5 video engine redesign (see `HANDOFF.md` BUG-18), narration TTS execution was intentionally discontinued in favor of silent / BGM / cinema SFX audio modes, followed by Flyway `backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql` (V6 hotfix adding `'silent'` while retaining `'narrated'` in the SQL `CHECK` constraint for backward compatibility with older rows).

## Decision
1. Absence of narration TTS synthesis in `agent-python/app/video/router.py` and `agent-python/app/video/audio/mux.py` is **intentional design**, not a regression bug.
2. Code reviewers and automated audits (`aicr-judge`) must NOT flag missing narration TTS execution as a defect.
3. Legacy narration schema columns and `'narrated'` CHECK values remain tolerated for backward compatibility with older projects until explicitly scheduled for cleanup.
