package com.ordo.modules.connection.service;

import com.ordo.common.TraceIdFilter;
import com.ordo.gateway.PythonRagClient;
import com.ordo.guard.AiDailyBudgetService;
import org.redisson.api.RLock;
import org.redisson.api.RedissonClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Runs per-user asynchronous knowledge-base re-indexing after embedding model switches or manual retry.
 * Uses a dedicated per-user lock separate from AiConcurrencyLockService so drafting is never blocked.
 */
@Component
public class EmbeddingReindexWorker {

    private static final Logger log = LoggerFactory.getLogger(EmbeddingReindexWorker.class);
    private static final String REINDEX_LOCK_PREFIX = "lock:embedding:reindex:";
    private static final long REINDEX_LEASE_SECONDS = 900L;

    private final ConnectionRepository repository;
    private final PythonRagClient pythonRagClient;
    private final AiDailyBudgetService budgetService;
    private final RedissonClient redissonClient;

    private final AtomicLong ownerIdSeq = new AtomicLong(50_000L);
    private final ConcurrentHashMap<Long, ReindexProgress> progressByUser = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<Long, AtomicBoolean> localLocks = new ConcurrentHashMap<>();

    public EmbeddingReindexWorker(
            ConnectionRepository repository,
            PythonRagClient pythonRagClient,
            AiDailyBudgetService budgetService,
            RedissonClient redissonClient
    ) {
        this.repository = repository;
        this.pythonRagClient = pythonRagClient;
        this.budgetService = budgetService;
        this.redissonClient = redissonClient;
    }

    public Map<String, Object> getProgressSnapshot(long userId) {
        ReindexProgress p = progressByUser.get(userId);
        if (p == null) {
            return Map.of(
                    "running", false,
                    "processed", 0,
                    "total", 0,
                    "succeeded", 0,
                    "failed", 0,
                    "targetModel", "",
                    "lastError", ""
            );
        }
        return p.toMap();
    }

    public boolean isRunning(long userId) {
        ReindexProgress p = progressByUser.get(userId);
        return p != null && p.running;
    }

    @Async("ragIndexExecutor")
    public void reindexUserSourcesAsync(
            long userId,
            String targetModel,
            int targetDim,
            String providerId,
            boolean isExternalApi,
            Map<String, Object> embeddingPayload,
            List<String> sourceIds,
            String traceId
    ) {
        runReindexSync(userId, targetModel, targetDim, providerId, isExternalApi, embeddingPayload, sourceIds, traceId);
    }

    public void runReindexSync(
            long userId,
            String targetModel,
            String providerId,
            boolean isExternalApi,
            Map<String, Object> embeddingPayload,
            List<String> sourceIds,
            String traceId
    ) {
        runReindexSync(userId, targetModel, 0, providerId, isExternalApi, embeddingPayload, sourceIds, traceId);
    }

    public void runReindexSync(
            long userId,
            String targetModel,
            int targetDim,
            String providerId,
            boolean isExternalApi,
            Map<String, Object> embeddingPayload,
            List<String> sourceIds,
            String traceId
    ) {
        if (sourceIds == null || sourceIds.isEmpty()) {
            return;
        }
        String effectiveTrace = (traceId == null || traceId.isBlank())
                ? UUID.randomUUID().toString().replace("-", "")
                : traceId;
        long ownerThreadId = ownerIdSeq.incrementAndGet();
        RLock redisLock = redissonClient != null ? redissonClient.getLock(REINDEX_LOCK_PREFIX + userId) : null;
        AtomicBoolean localLock = localLocks.computeIfAbsent(userId, k -> new AtomicBoolean(false));

        if (!acquireLock(redisLock, localLock, ownerThreadId, userId)) {
            log.info("Skipping duplicate embedding reindex launch for userId={} (already running)", userId);
            return;
        }

        String prevTrace = MDC.get(TraceIdFilter.TRACE_ID_MDC_KEY);
        MDC.put(TraceIdFilter.TRACE_ID_MDC_KEY, effectiveTrace);
        ReindexProgress progress = new ReindexProgress(sourceIds.size(), targetModel);
        progressByUser.put(userId, progress);

        try {
            for (String sourceId : sourceIds) {
                // Stop gracefully if user switched embedding model or dimension again mid-job
                Map<String, String> meta = repository.getUserMeta(userId);
                String currentModel = resolveConfiguredModelFromMeta(meta);
                int currentDim = resolveConfiguredDimFromMeta(meta);
                if (!targetModel.equals(currentModel) || (targetDim > 0 && currentDim > 0 && targetDim != currentDim)) {
                    log.info("Stopping stale reindex job userId={} target={}:{} current={}:{}",
                            userId, targetModel, targetDim, currentModel, currentDim);
                    break;
                }

                long startedNs = System.nanoTime();
                try {
                    Map<String, Object> res = pythonRagClient.indexSource(
                            userId,
                            sourceId,
                            isExternalApi ? embeddingPayload : null,
                            effectiveTrace
                    );
                    progress.succeeded++;
                    if (isExternalApi && res != null) {
                        recordIndexUsage(userId, providerId, targetModel, res, effectiveTrace, true, null, startedNs);
                    }
                } catch (Exception ex) {
                    progress.failed++;
                    progress.lastError = sanitizeError(ex.getMessage());
                    log.warn("Embedding reindex failed userId={} sourceId={} model={} err={}",
                            userId, sourceId, targetModel, progress.lastError);
                    if (isExternalApi) {
                        recordIndexUsage(userId, providerId, targetModel, null, effectiveTrace, false, progress.lastError, startedNs);
                    }
                } finally {
                    progress.processed++;
                }
            }
        } finally {
            progress.running = false;
            progress.finishedAt = Instant.now().toString();
            releaseLock(redisLock, localLock, ownerThreadId, userId);
            if (prevTrace == null) {
                MDC.remove(TraceIdFilter.TRACE_ID_MDC_KEY);
            } else {
                MDC.put(TraceIdFilter.TRACE_ID_MDC_KEY, prevTrace);
            }
        }
    }

    private void recordIndexUsage(
            long userId,
            String providerId,
            String model,
            Map<String, Object> res,
            String traceId,
            boolean success,
            String errorMsg,
            long startedNs
    ) {
        try {
            int promptTokens = res != null && res.get("promptTokens") instanceof Number n ? Math.max(0, n.intValue()) : 0;
            int totalTokens = res != null && res.get("totalTokens") instanceof Number n ? Math.max(0, n.intValue()) : promptTokens;
            if (success && totalTokens <= 0) {
                return;
            }
            BigDecimal estCny = BigDecimal.ZERO;
            if (res != null && res.get("estimatedCny") instanceof Number n) {
                estCny = BigDecimal.valueOf(Math.max(0.0, n.doubleValue())).setScale(4, RoundingMode.HALF_UP);
            }
            int latencyMs = res != null && res.get("embedLatencyMs") instanceof Number n && n.intValue() > 0
                    ? n.intValue()
                    : (int) Math.max(1L, (System.nanoTime() - startedNs) / 1_000_000L);
            String dayKey = budgetService.currentDbDayKey();
            repository.insertUsageLog(
                    userId,
                    "emb_idx_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16),
                    dayKey,
                    providerId,
                    model,
                    success ? "success" : "failed",
                    promptTokens,
                    0,
                    totalTokens,
                    estCny,
                    errorMsg,
                    "embedding_index",
                    traceId,
                    null,
                    latencyMs
            );
        } catch (Exception logEx) {
            log.debug("Failed to insert embedding index usage log: {}", logEx.getMessage());
        }
    }

    private boolean acquireLock(RLock redisLock, AtomicBoolean localLock, long ownerThreadId, long userId) {
        if (!localLock.compareAndSet(false, true)) {
            return false;
        }
        if (redisLock == null) {
            return true;
        }
        try {
            boolean ok = Boolean.TRUE.equals(
                    redisLock.tryLockAsync(0L, REINDEX_LEASE_SECONDS, TimeUnit.SECONDS, ownerThreadId)
                            .toCompletableFuture()
                            .get(3, TimeUnit.SECONDS)
            );
            if (!ok) {
                localLock.set(false);
            }
            return ok;
        } catch (Exception ex) {
            log.warn("Redis reindex lock unavailable for userId={}, falling back to local lock: {}", userId, ex.getMessage());
            return true;
        }
    }

    private void releaseLock(RLock redisLock, AtomicBoolean localLock, long ownerThreadId, long userId) {
        localLock.set(false);
        if (redisLock == null) {
            return;
        }
        try {
            redisLock.unlockAsync(ownerThreadId).toCompletableFuture().get(2, TimeUnit.SECONDS);
        } catch (Exception ex) {
            log.debug("Reindex Redis unlock ignored for userId={}: {}", userId, ex.getMessage());
        }
    }

    private static String resolveConfiguredModelFromMeta(Map<String, String> meta) {
        if (meta == null) {
            return com.ordo.modules.connection.model.PresetProviders.BUILTIN_EMBEDDING_MODEL;
        }
        String mode = meta.getOrDefault(EmbeddingService.META_EMBEDDING_MODE, "builtin");
        if (!"custom".equalsIgnoreCase(mode)) {
            return com.ordo.modules.connection.model.PresetProviders.BUILTIN_EMBEDDING_MODEL;
        }
        String m = meta.getOrDefault(EmbeddingService.META_EMBEDDING_MODEL, "").trim();
        return m.isEmpty() ? com.ordo.modules.connection.model.PresetProviders.BUILTIN_EMBEDDING_MODEL : m;
    }

    private static int resolveConfiguredDimFromMeta(Map<String, String> meta) {
        if (meta == null) {
            return com.ordo.modules.connection.model.PresetProviders.BUILTIN_EMBEDDING_DIM;
        }
        String mode = meta.getOrDefault(EmbeddingService.META_EMBEDDING_MODE, "builtin");
        if (!"custom".equalsIgnoreCase(mode)) {
            return com.ordo.modules.connection.model.PresetProviders.BUILTIN_EMBEDDING_DIM;
        }
        try {
            int d = Integer.parseInt(meta.getOrDefault(EmbeddingService.META_EMBEDDING_DIM, "0").trim());
            return Math.max(0, d);
        } catch (NumberFormatException ex) {
            return 0;
        }
    }

    private static String sanitizeError(String msg) {
        if (msg == null || msg.isBlank()) {
            return "向量化索引失败";
        }
        String clean = msg.replaceAll("Bearer\\s+[\\S]+", "Bearer ***");
        return clean.length() > 300 ? clean.substring(0, 300) : clean;
    }

    private static final class ReindexProgress {
        volatile boolean running = true;
        volatile int processed = 0;
        final int total;
        volatile int succeeded = 0;
        volatile int failed = 0;
        final String targetModel;
        final String startedAt = Instant.now().toString();
        volatile String finishedAt = null;
        volatile String lastError = "";

        ReindexProgress(int total, String targetModel) {
            this.total = total;
            this.targetModel = targetModel;
        }

        Map<String, Object> toMap() {
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("running", running);
            out.put("processed", processed);
            out.put("total", total);
            out.put("succeeded", succeeded);
            out.put("failed", failed);
            out.put("targetModel", targetModel);
            out.put("startedAt", startedAt);
            out.put("finishedAt", finishedAt);
            out.put("lastError", lastError);
            return out;
        }
    }
}
