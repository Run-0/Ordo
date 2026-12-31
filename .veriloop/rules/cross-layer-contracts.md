# Cross-Layer Contracts (Ordo v2)

Shared constraints verified across PostgreSQL Flyway migrations, `backend-java`, `agent-python`, `frontend`, and `render-worker-node`.

## Registered Contracts

### 1. Video Scene `badge` Length
- DB DDL (`backend-java/src/main/resources/db/migration/V3__video_engine_schema.sql`): max 32 chars.
- Java (`backend-java/src/main/java/com/ordo/modules/video/`): truncate/enforce `<= 32` characters before persistence.
- Python (`agent-python/app/video/workflows/storyboard_normalize.py`): keep normalized badge `<= 32` chars.

### 2. Render Worker Infrastructure Error Propagation (`isInfraError`)
- Node (`render-worker-node/server.mjs`): return HTTP `503` with `{"isInfraError": true, ...}` on browser/FFmpeg/CDP infrastructure failures (distinct from scene code 4xx/500 errors).
- Python (`agent-python/app/video/renderer_client.py`): propagate `isInfraError` flag faithfully so callers avoid blaming user scene HTML.

### 3. Video `audio_mode` Enum & Cinema V2 Narrated / Silent / BGM / SFX Semantics
- DB DDL (`backend-java/src/main/resources/db/migration/V8__video_audio_mode_cinema_sfx.sql`, `backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql`): supports `cinema_sfx`, `beat_sync`, `narrated`, and `silent` modes (see updated `ADR-0001`).
- Python (`agent-python/app/video/audio/narration_align.py`, `mux.py`): `narrated` synthesizes word-aligned `edge-tts` tracks and mixes them with ducked BGM/ambient bed; offline TTS degrades with warnings.
- Java / Python / Frontend: silent export (`audioModeOverride='silent'`, optional `hideSubtitles=true`) must never overwrite or silently fall back to the master video track URL.

### 4. Multi-Tenant Isolation Key (`user_id`)
- Every tenant-owned table and repository mutation (`backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java` and sibling repositories) must constrain `WHERE ... AND user_id = ?`.

### 5. Media URL Cache Busting (`&v=`)
- Java (`backend-java/src/main/java/com/ordo/modules/video/VideoMediaFileHelper.java`) appends `&v=` version signatures; Frontend (`frontend/src/composables/useVideoStudio.js`) consumes versioned URLs verbatim without stripping query params.

### 6. Truncated HTTP-200 Provider-Billed Usage & Daily Budget Settlement
- Python (`agent-python/app/llm/client.py`, `agent-python/app/llm/types.py`): HTTP-200 responses terminated with `finish_reason='length'` or `'content_filter'` remain `status='failed'` while recording real provider-billed `promptTokens`, `completionTokens`, `totalTokens`, and `estimatedCny > 0`.
- Java (`backend-java/src/main/java/com/ordo/modules/ai/service/AiStreamingService.java`, `AiWorkflowService.java`, `VideoExecutionSupport.java`, `ConnectionRepository.java`): budget settlement and `getTodaySpentCny` count all non-embedding rows with `estimated_cny > 0`, while true transport/auth failures with `estimated_cny = 0` refund pre-deduction.

### 7. Per-User Redisson Lock Lease vs RPC & Stream Deadlines
- Video single-task RPC (`backend-java/src/main/java/com/ordo/gateway/PythonVideoClient.java` `RENDER_TIMEOUT_MS = 900_000`) must stay strictly below `VideoExecutionSupport.java` single-task Redisson lock lease (`930L` seconds).
- Workflow SSE (`backend-java/src/main/java/com/ordo/gateway/PythonWorkflowClient.java` `STREAM_TIMEOUT_MS = 155_000` hard wall-clock deadline) must stay strictly below `AiConcurrencyLockService.java` `DEFAULT_LEASE_SECONDS = 180L`.
