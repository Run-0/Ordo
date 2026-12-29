---
id: PIT-0003
title: Frontend Unmount Abort, Monotonic Sequence & Double-Click Guard
status: active
recurrence_count: 1
tags: ["frontend", "vue", "race-condition", "abort", "video"]
applies_to:
  - "frontend/src/composables/video/useVideoJobRunner.js"
  - "frontend/src/composables/useVideoStudio.js"
  - "frontend/src/composables/video/useVideoAssetsAndExport.js"
  - "frontend/src/components/video/VideoModals.vue"
  - "frontend/src/pages/VideoPage.vue"
severity: P1
source: "BUG-06, BUG-07, BUG-23 (commit 26cf6da)"
---

# PIT-0003: Frontend Abort, Request Sequence & Double-Click Guard

## Root Cause
Rapid project switching, overlapping async fetches, unmounted SSE/job runners, and repeated button clicks caused stale responses to overwrite active state, duplicate billable jobs, or wrong asset exports.

## Guardrails & Required Invariants
1. **Abort & unmount cleanup**: `frontend/src/composables/video/useVideoJobRunner.js` and `frontend/src/composables/useVideoStudio.js` must abort any previous `AbortController` on replacement and clean up timers/controllers on `onUnmounted`.
2. **Monotonic sequence guard**: Detail/list loaders must increment a monotonic `detailReqSeq` and discard stale responses whose sequence no longer matches the latest request.
3. **Busy guard & explicit asset targets**: Guard submit actions with `busy.value` (and modal loading/inline error states in `frontend/src/components/video/VideoModals.vue` and `frontend/src/pages/VideoPage.vue`); in `frontend/src/composables/video/useVideoAssetsAndExport.js`, capture `projectId` up front and never silently fall back a silent-export request to the master video URL.
