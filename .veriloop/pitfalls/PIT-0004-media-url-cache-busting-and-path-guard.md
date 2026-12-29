---
id: PIT-0004
title: Media URL Cache-Busting & Strict Path Containment
status: active
recurrence_count: 1
tags: ["security", "path-traversal", "media", "cache", "python", "java", "node"]
applies_to:
  - "backend-java/src/main/java/com/ordo/modules/video/VideoMediaFileHelper.java"
  - "agent-python/app/video/path_guard.py"
  - "agent-python/app/video/audio/mux.py"
  - "render-worker-node/server.mjs"
  - "render-worker-node/core/html_cdp_browser.mjs"
severity: P1
source: "BUG-08, BUG-21 (commit 26cf6da)"
---

# PIT-0004: Media URL Cache-Busting & Path Containment Guard

## Root Cause
Re-rendered video/preview files reused the same filename without a version query parameter (serving stale browser cache), while media paths passed between Java, Python, and the Node renderer risked escaping allowed workspace/media directories or leaking temp files.

## Guardrails & Required Invariants
1. **Versioned URLs & cleanup**: Use `backend-java/src/main/java/com/ordo/modules/video/VideoMediaFileHelper.java` to append `&v=` cache-busting signatures on rendered assets and run best-effort cleanup of superseded media files.
2. **Strict path containment**: Validate all user/service-supplied media and output paths through `agent-python/app/video/path_guard.py` (resolved canonical path must stay strictly inside the allowed base root) before passing to `agent-python/app/video/audio/mux.py` or `render-worker-node/server.mjs`.
3. **Temp directory hygiene**: `render-worker-node/server.mjs` and `render-worker-node/core/html_cdp_browser.mjs` must sweep `/tmp/ordo-s-*` artifacts and close/kill CDP browser processes on timeout or disconnect.
