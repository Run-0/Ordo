package com.ordo.guard;

import com.ordo.common.ApiException;
import org.redisson.api.RLock;
import org.redisson.api.RedissonClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

@Service
public class AiConcurrencyLockService {

    private static final Logger log = LoggerFactory.getLogger(AiConcurrencyLockService.class);
    private static final String LOCK_PREFIX = "lock:ai:";
    private static final String META_PREFIX = "lock:ai:meta:";
    private static final long DEFAULT_LEASE_SECONDS = 180L;
    private static final java.util.Set<String> ALLOWED_EXTRA_META_KEYS = java.util.Set.of("jobId", "projectId", "sceneId");

    private final RedissonClient redissonClient;
    private final StringRedisTemplate redisTemplate;
    private final String instanceId = UUID.randomUUID().toString();
    private final AtomicLong ownerIdSeq = new AtomicLong(1000L);
    private final ConcurrentHashMap<Long, String> localActiveTokens = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<Long, ActiveExecution> localExecutions = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, Long> cancelledReleasedTokens = new ConcurrentHashMap<>();
    private static final long CANCELLED_TOKEN_RETENTION_MS = 3_600_000L;

    public AiConcurrencyLockService(RedissonClient redissonClient, StringRedisTemplate redisTemplate) {
        this.redissonClient = redissonClient;
        this.redisTemplate = redisTemplate;
    }

    public LockHandle tryAcquire(long userId, String taskLabel) {
        return tryAcquire(userId, taskLabel, inferPageFromTaskLabel(taskLabel), DEFAULT_LEASE_SECONDS, null);
    }

    public LockHandle tryAcquire(long userId, String taskLabel, long leaseSeconds) {
        return tryAcquire(userId, taskLabel, inferPageFromTaskLabel(taskLabel), leaseSeconds, null);
    }

    public LockHandle tryAcquire(long userId, String taskLabel, String page) {
        return tryAcquire(userId, taskLabel, page, DEFAULT_LEASE_SECONDS, null);
    }

    public LockHandle tryAcquire(long userId, String taskLabel, String page, long leaseSeconds) {
        return tryAcquire(userId, taskLabel, page, leaseSeconds, null);
    }

    public LockHandle tryAcquireAsync(long userId, String taskLabel, String page) {
        return tryAcquireInternal(userId, taskLabel, page, DEFAULT_LEASE_SECONDS, null, false);
    }

    public LockHandle tryAcquire(long userId, String taskLabel, String page, long leaseSeconds, Map<String, String> extraMeta) {
        return tryAcquireInternal(userId, taskLabel, page, leaseSeconds, extraMeta, true);
    }

    private LockHandle tryAcquireInternal(
            long userId,
            String taskLabel,
            String page,
            long leaseSeconds,
            Map<String, String> extraMeta,
            boolean bindCurrentThread
    ) {
        String lockKey = LOCK_PREFIX + userId;
        RLock lock = redissonClient.getLock(lockKey);
        long ownerThreadId = ownerIdSeq.incrementAndGet();

        boolean acquired;
        try {
            acquired = Boolean.TRUE.equals(
                    lock.tryLockAsync(0L, leaseSeconds, TimeUnit.SECONDS, ownerThreadId)
                            .toCompletableFuture()
                            .get(3, TimeUnit.SECONDS)
            );
        } catch (Exception ex) {
            log.error("Failed to acquire Redis AI lock for user={}: {}", userId, ex.getMessage());
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "并发保护锁服务暂不可用，请稍后重试。");
        }

        if (!acquired) {
            throw new ApiException(HttpStatus.CONFLICT, "另一个模型请求正在执行，请稍后再试。", "REQUEST_LOCKED");
        }

        String token = UUID.randomUUID().toString();
        String startedAt = Instant.now().toString();
        String safeTaskLabel = (taskLabel == null || taskLabel.isBlank()) ? "AI 任务" : taskLabel.trim();
        String resolvedPage = (page != null && !page.isBlank()) ? page.trim() : inferPageFromTaskLabel(safeTaskLabel);
        LockHandle handle = new LockHandle(userId, ownerThreadId, token, startedAt);
        ActiveExecution exec = new ActiveExecution(handle, bindCurrentThread ? Thread.currentThread() : null);
        localActiveTokens.put(userId, token);
        localExecutions.put(userId, exec);

        String metaKey = META_PREFIX + userId;
        Map<String, String> meta = new LinkedHashMap<>();
        meta.put("instanceId", instanceId);
        meta.put("token", token);
        meta.put("taskLabel", safeTaskLabel);
        meta.put("page", resolvedPage);
        meta.put("startedAt", startedAt);
        if (extraMeta != null) {
            for (String key : ALLOWED_EXTRA_META_KEYS) {
                String value = extraMeta.get(key);
                if (value != null && !value.isBlank()) {
                    meta.put(key, value.trim());
                }
            }
        }
        try {
            // Clear any surviving hash fields from an expired lock before writing fresh metadata.
            redisTemplate.delete(metaKey);
            redisTemplate.opsForHash().putAll(metaKey, meta);
            redisTemplate.expire(metaKey, Duration.ofSeconds(leaseSeconds + 5));
        } catch (Exception ex) {
            log.error("Failed to persist Redis AI lock metadata for user={}: {}", userId, ex.getMessage());
            localExecutions.remove(userId, exec);
            localActiveTokens.remove(userId, token);
            unlockRedissonSafely(userId, ownerThreadId);
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "并发保护锁服务暂不可用，请稍后重试。");
        }

        return handle;
    }

    public static String inferPageFromTaskLabel(String taskLabel) {
        if (taskLabel == null || taskLabel.isBlank()) {
            return "";
        }
        String clean = taskLabel.trim();
        if ("视频分镜脚本".equals(clean)) {
            return "studio";
        }
        if (clean.startsWith("视频")) {
            return "video";
        }
        if (clean.contains("选题")) {
            return "planning";
        }
        if (clean.contains("想法")) {
            return "idea";
        }
        if (clean.contains("起草") || clean.contains("微调") || clean.contains("核查")) {
            return "studio";
        }
        if (clean.contains("诊断")) {
            return "diagnose";
        }
        return "";
    }

    public void registerCancelHook(LockHandle handle, Runnable hook) {
        if (handle == null || hook == null) {
            return;
        }
        ActiveExecution exec = localExecutions.get(handle.userId());
        if (exec != null && handle.token().equals(exec.handle.token())) {
            exec.cancelHook.set(hook);
            if (exec.cancelled.get()) {
                runCancelHookSafe(exec);
            }
            return;
        }
        if (cancelledReleasedTokens.containsKey(handle.token())) {
            try {
                hook.run();
            } catch (Exception ex) {
                log.warn("AI cancel hook warning for user={}: {}", handle.userId(), ex.getMessage());
            }
        }
    }

    public boolean isCancelled(LockHandle handle) {
        if (handle == null) {
            return false;
        }
        ActiveExecution exec = localExecutions.get(handle.userId());
        return exec != null && handle.token().equals(exec.handle.token()) && exec.cancelled.get();
    }

    public boolean cancelActiveForUser(long userId) {
        ActiveExecution exec = localExecutions.get(userId);
        if (exec == null) {
            return false;
        }
        exec.cancelled.set(true);
        // Atomically claim release before interrupting or recording token so we never interrupt a recycled
        // worker thread or leak cancelledReleasedTokens when releaseExecution finishes concurrently.
        if (!exec.released.compareAndSet(false, true)) {
            return false;
        }
        localExecutions.remove(userId, exec);
        recordCancelledToken(exec.handle.token());
        runCancelHookSafe(exec);
        if (exec.thread != null && exec.thread != Thread.currentThread()) {
            exec.thread.interrupt();
        }
        // Release Redis lock immediately (idempotent with worker's finally release) so user can retry right away
        releaseRedisLock(exec.handle);
        return true;
    }

    private void recordCancelledToken(String token) {
        long now = System.currentTimeMillis();
        if (cancelledReleasedTokens.size() >= 64) {
            long cutoff = now - CANCELLED_TOKEN_RETENTION_MS;
            cancelledReleasedTokens.entrySet().removeIf(e -> e.getValue() < cutoff);
        }
        cancelledReleasedTokens.put(token, now);
    }

    private void runCancelHookSafe(ActiveExecution exec) {
        Runnable hook = exec.cancelHook.getAndSet(null);
        if (hook != null) {
            try {
                hook.run();
            } catch (Exception ex) {
                log.warn("AI cancel hook warning for user={}: {}", exec.handle.userId(), ex.getMessage());
            }
        }
    }

    public void release(LockHandle handle) {
        if (handle == null) {
            return;
        }
        if (cancelledReleasedTokens.remove(handle.token()) != null) {
            return;
        }
        ActiveExecution exec = localExecutions.get(handle.userId());
        if (exec != null && handle.token().equals(exec.handle.token())) {
            releaseExecution(exec);
            return;
        }
        releaseRedisLock(handle);
    }

    private void releaseExecution(ActiveExecution exec) {
        if (!exec.released.compareAndSet(false, true)) {
            return;
        }
        localExecutions.remove(exec.handle.userId(), exec);
        releaseRedisLock(exec.handle);
    }

    private void releaseRedisLock(LockHandle handle) {
        long userId = handle.userId();
        localActiveTokens.remove(userId, handle.token());

        // Clear interrupt status during Redis/Redisson cleanup so Lettuce/Redisson unlock doesn't abort early.
        boolean wasInterrupted = Thread.interrupted();
        try {
            try {
                String metaKey = META_PREFIX + userId;
                Object currentToken = redisTemplate.opsForHash().get(metaKey, "token");
                if (handle.token().equals(currentToken)) {
                    redisTemplate.delete(metaKey);
                }
            } catch (Exception ex) {
                log.warn("Release AI lock metadata warning for user={}: {}", userId, ex.getMessage());
            }
            unlockRedissonSafely(userId, handle.ownerThreadId());
        } finally {
            if (wasInterrupted) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private void unlockRedissonSafely(long userId, long ownerThreadId) {
        RLock lock = redissonClient.getLock(LOCK_PREFIX + userId);
        try {
            lock.unlockAsync(ownerThreadId).toCompletableFuture().get(3, TimeUnit.SECONDS);
        } catch (Exception ex) {
            log.warn("Release AI lock warning for user={}: {}", userId, ex.getMessage());
        }
    }

    public Map<String, Object> inspectLock(long userId) {
        RLock lock = redissonClient.getLock(LOCK_PREFIX + userId);
        boolean locked = lock.isLocked();
        String localToken = localActiveTokens.get(userId);
        Map<Object, Object> meta = redisTemplate.opsForHash().entries(META_PREFIX + userId);

        if (!locked && localToken == null) {
            return null;
        }

        boolean isLocalActive = localToken != null;
        String metaInstance = meta != null && meta.get("instanceId") != null ? String.valueOf(meta.get("instanceId")) : null;
        String startedAt = meta != null && meta.get("startedAt") != null ? String.valueOf(meta.get("startedAt")) : null;
        String taskLabel = meta != null && meta.get("taskLabel") != null ? String.valueOf(meta.get("taskLabel")) : "AI 任务";
        String metaPage = meta != null && meta.get("page") != null ? String.valueOf(meta.get("page")).trim() : "";
        String page = !metaPage.isBlank() ? metaPage : inferPageFromTaskLabel(taskLabel);

        // If lock exists in Redis, owned by THIS instanceId, but no local active token -> stale crash/orphan lock
        boolean isStale = !isLocalActive && (metaInstance == null || instanceId.equals(metaInstance));

        Map<String, Object> info = new LinkedHashMap<>();
        info.put("kind", isLocalActive ? "active" : (isStale ? "stale" : "external"));
        info.put("taskLabel", taskLabel);
        info.put("page", page);
        info.put("startedAt", startedAt);
        info.put("canClear", !isLocalActive);
        if (meta != null) {
            for (String key : ALLOWED_EXTRA_META_KEYS) {
                Object val = meta.get(key);
                if (val != null) {
                    String str = String.valueOf(val).trim();
                    if (!str.isBlank()) {
                        info.put(key, str);
                    }
                }
            }
        }
        return info;
    }

    public void clearStaleLock(long userId) {
        if (localActiveTokens.containsKey(userId)) {
            throw new ApiException(HttpStatus.CONFLICT, "后台仍有 AI 任务正在运行，请等待完成，不能强制解除保护锁。", "REQUEST_LOCKED");
        }
        RLock lock = redissonClient.getLock(LOCK_PREFIX + userId);
        if (lock.isLocked()) {
            lock.forceUnlock();
        }
        redisTemplate.delete(META_PREFIX + userId);
    }

    public record LockHandle(
            long userId,
            long ownerThreadId,
            String token,
            String startedAt
    ) {
    }

    private static final class ActiveExecution {
        private final LockHandle handle;
        private final Thread thread;
        private final AtomicBoolean cancelled = new AtomicBoolean(false);
        private final AtomicBoolean released = new AtomicBoolean(false);
        private final AtomicReference<Runnable> cancelHook = new AtomicReference<>();

        private ActiveExecution(LockHandle handle, Thread thread) {
            this.handle = handle;
            this.thread = thread;
        }
    }
}
