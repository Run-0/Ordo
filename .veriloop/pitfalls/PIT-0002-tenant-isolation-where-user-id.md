---
id: PIT-0002
title: Multi-Tenant SQL Isolation Requires WHERE user_id
status: active
recurrence_count: 1
tags: ["security", "tenant-isolation", "sql", "java", "video"]
applies_to:
  - "backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java"
  - "backend-java/src/main/java/com/ordo/modules/workspace/repository/WorkspaceRepository.java"
severity: P0
source: "BUG-24 (commit 26cf6da)"
---

# PIT-0002: Multi-Tenant SQL Isolation (`WHERE user_id = ?`)

## Root Cause
In `backend-java/src/main/java/com/ordo/modules/video/VideoRepository.java`, `updateStylePreviewMeta` previously updated by `WHERE id = ?` without scoping by `user_id`, violating multi-tenant isolation.

## Guardrails & Required Invariants
1. Every `SELECT`, `UPDATE`, and `DELETE` against tenant-owned tables (`video_projects`, `video_scenes`, `video_styles`, `items`, `sources`, `user_ai_credentials`, etc.) MUST include `AND user_id = ?` in the SQL `WHERE` clause (not only in a prior service-layer check).
2. Add a cross-tenant negative test in `backend-java/src/test/java/com/ordo/modules/video/VideoServiceTest.java` whenever adding new repository write methods.
