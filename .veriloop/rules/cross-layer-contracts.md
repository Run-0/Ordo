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

### 3. Video `audio_mode` Enum & V5 Silent/BGM/SFX Semantics
- DB DDL (`backend-java/src/main/resources/db/migration/V8__video_audio_mode_cinema_sfx.sql`, `backend-java/src/main/resources/db/migration/V15__video_audio_mode_silent.sql`): supports silent, BGM, and cinema SFX modes (no narration TTS per `ADR-0001`).
- Java / Python / Frontend: silent export must never silently fall back to the master video track URL.

### 4. Multi-Tenant Isolation Key (`user_id`)
- Every tenant-owned table and repository mutation (`backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java` and sibling repositories) must constrain `WHERE ... AND user_id = ?`.

### 5. Media URL Cache Busting (`&v=`)
- Java (`backend-java/src/main/java/com/ordo/modules/video/VideoMediaFileHelper.java`) appends `&v=` version signatures; Frontend (`frontend/src/composables/useVideoStudio.js`) consumes versioned URLs verbatim without stripping query params.
