---
id: PIT-0001
title: Async Video Job Terminal-State & Cancel Guard
status: active
recurrence_count: 1
tags: ["async", "concurrency", "cancellation", "video", "redis", "java"]
applies_to:
  - "backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java"
  - "backend-java/src/main/java/com/ordo/modules/video/VideoExecutionSupport.java"
  - "backend-java/src/main/java/com/ordo/modules/video/VideoProgressHub.java"
  - "backend-java/src/main/java/com/ordo/modules/video/VideoBatchAndExportService.java"
  - "backend-java/src/main/java/com/ordo/modules/video/VideoSceneCodeService.java"
severity: P1
source: "BUG-02, BUG-03, BUG-04 (commit 26cf6da)"
---

# PIT-0001: Async Terminal-State & Cancel Guard

## Root Cause
Long-running video render/code-gen jobs can race with user cancellation or throw unchecked `RuntimeException`, causing cancelled jobs to be overwritten back to `RUNNING`/`DONE`, stuck locks, or leaked SSE emitters across nodes.

## Guardrails & Required Invariants
1. **DB terminal-state guard**: In `backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java`, `updateJobStatus` must never transition a job out of an uppercase terminal state (`CANCELLED` / `DONE` / `FAILED`).
2. **In-memory cancel guard & SSE hub hygiene**: `backend-java/src/main/java/com/ordo/modules/video/VideoExecutionSupport.java` owns the in-memory cancel guard in `emitProgress` (rejecting late progress updates for cancelled jobs); `backend-java/src/main/java/com/ordo/modules/video/VideoProgressHub.java` owns `publish()`, atomic `remove()` of dead emitters, and Redis `PatternTopic` + `_originNode` deduplication.
3. **Cancel checks & unchecked exception handling**: `backend-java/src/main/java/com/ordo/modules/video/VideoBatchAndExportService.java` (`executeRenderProject`) and `backend-java/src/main/java/com/ordo/modules/video/VideoSceneCodeService.java` must check cancellation before writing results and catch `RuntimeException` to transition job state cleanly.
