---
id: PIT-0005
title: Redis Lock, Daily Budget Ledger & SSE Executor Lifecycle Invariants
status: active
recurrence_count: 1
tags: ["concurrency", "redis", "budget", "timeout", "java"]
applies_to:
  - "backend-java/src/main/java/com/ordo/guard/AiConcurrencyLockService.java"
  - "backend-java/src/main/java/com/ordo/guard/AiDailyBudgetService.java"
  - "backend-java/src/main/java/com/ordo/gateway/PythonWorkflowClient.java"
  - "backend-java/src/main/java/com/ordo/gateway/AsyncConfig.java"
  - "backend-java/src/main/java/com/ordo/modules/ai/service/AiStreamingService.java"
  - "backend-java/src/main/java/com/ordo/modules/video/VideoExecutionSupport.java"
severity: P1
source: "Audit AICR audit-guard-llm (C-001, C-003, C-012, C-013, C-014, C-016, C-017, C-019)"
---

# PIT-0005: Redis Lock, Budget Ledger & SSE Executor Invariants

## Root Cause
1. Async SSE endpoints (`AiStreamingService`) acquired locks on Tomcat worker threads and returned `SseEmitter` immediately; cancelling then interrupted a recycled Tomcat thread.
2. Lock metadata write failures leaked Redisson locks and poisoned `localActiveTokens`, while `releaseRedisLock` skipped `unlockAsync` if Lettuce failed or the worker thread was already interrupted.
3. `SETTLE_SCRIPT` wrote `"0"` when a Redis budget key was absent after restart, bypassing PostgreSQL `dbBaselineHao` recovery, and callers querying `dbDayKey` before midnight could pass yesterday's spend into tomorrow's Redis key.
4. `Flux.timeout(Duration)` only enforced inter-item idle timeout, allowing trickling streams to outlive the 180s lock; `VideoExecutionSupport` held a 600s lock around a 900s RPC; `aiSseExecutor` used `AbortPolicy` and immediate `shutdownNow()`.

## Guardrails & Required Invariants
1. Async SSE lock holders must call `tryAcquireAsync` (no thread binding); `cancelActiveForUser` must atomically claim `exec.released` before interrupting or recording tokens.
2. `tryAcquire` must delete stale `metaKey` before `putAll` and roll back local maps + compensating `unlockAsync` on Redis errors; `releaseRedisLock` must isolate metadata cleanup in its own `try/catch` and clear/restore thread interrupt status around Redis/Redisson cleanup.
3. `SETTLE_SCRIPT` must return `0` without `SET` when `not raw`; `PRE_DEDUCT_SCRIPT` must enforce `math.max(redisVal, dbBaselineHao)`; callers must pass `dbDayKey` via `preDeductForDay`.
4. Every RPC/stream hard wall-clock deadline (`PythonWorkflowClient.applyStreamDeadlines`, `PythonVideoClient.RENDER_TIMEOUT_MS`) must stay strictly below its Redisson lock lease, and `aiSseExecutor` must never silently drop cleanup callbacks (`CallerRunsPolicy` + graceful shutdown + inline fallback).
