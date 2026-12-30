package com.ordo.guard;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.redisson.api.RFuture;
import org.redisson.api.RLock;
import org.redisson.api.RedissonClient;
import org.springframework.data.redis.core.HashOperations;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.http.HttpStatus;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class AiGuardServicesTest {

    private StringRedisTemplate redisTemplate;
    private RedissonClient redissonClient;
    private Map<String, Map<Object, Object>> hashStore;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redisTemplate = mock(StringRedisTemplate.class);
        redissonClient = mock(RedissonClient.class);
        hashStore = new ConcurrentHashMap<>();
        HashOperations<String, Object, Object> hashOps = mock(HashOperations.class);
        when(redisTemplate.opsForHash()).thenReturn(hashOps);
        doAnswer(inv -> {
            hashStore.put(inv.getArgument(0), new HashMap<>(inv.getArgument(1)));
            return null;
        }).when(hashOps).putAll(anyString(), anyMap());
        when(hashOps.entries(anyString())).thenAnswer(inv -> hashStore.getOrDefault(inv.getArgument(0), Map.of()));
        when(hashOps.get(anyString(), any())).thenAnswer(inv -> {
            Map<Object, Object> m = hashStore.get(inv.getArgument(0));
            return m == null ? null : m.get(inv.getArgument(1));
        });
        when(redisTemplate.delete(anyString())).thenAnswer(inv -> hashStore.remove(inv.getArgument(0)) != null);
    }

    @Test
    @SuppressWarnings("unchecked")
    void concurrencyLockReturns409OnDuplicateAcquireAndBlocksUnlockWhileActive() {
        AtomicBoolean held = new AtomicBoolean(false);
        RLock mockLock = mock(RLock.class);
        when(redissonClient.getLock("lock:ai:7")).thenReturn(mockLock);
        when(mockLock.isLocked()).thenAnswer(inv -> held.get());
        when(mockLock.tryLockAsync(anyLong(), anyLong(), any(TimeUnit.class), anyLong())).thenAnswer(inv -> {
            RFuture<Boolean> f = mock(RFuture.class);
            boolean ok = held.compareAndSet(false, true);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(ok));
            return f;
        });
        when(mockLock.unlockAsync(anyLong())).thenAnswer(inv -> {
            held.set(false);
            RFuture<Void> f = mock(RFuture.class);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(null));
            return f;
        });

        AiConcurrencyLockService svc = new AiConcurrencyLockService(redissonClient, redisTemplate);

        AiConcurrencyLockService.LockHandle handle = svc.tryAcquire(7L, "AI 资料起草");
        assertThat(handle.userId()).isEqualTo(7L);

        // Concurrent request for same user -> 409 REQUEST_LOCKED
        assertThatThrownBy(() -> svc.tryAcquire(7L, "第二次请求"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException ae = (ApiException) ex;
                    assertThat(ae.getStatus()).isEqualTo(HttpStatus.CONFLICT);
                    assertThat(ae.getCode()).isEqualTo("REQUEST_LOCKED");
                });

        // Cannot clear active lock -> 409
        assertThatThrownBy(() -> svc.clearStaleLock(7L))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getStatus())
                .isEqualTo(HttpStatus.CONFLICT);

        // Release and re-acquire succeeds
        svc.release(handle);
        AiConcurrencyLockService.LockHandle second = svc.tryAcquire(7L, "再次起草");
        assertThat(second).isNotNull();

        // Cancel active user request runs hook & immediately releases lock for retry
        AtomicBoolean hookCalled = new AtomicBoolean(false);
        svc.registerCancelHook(second, () -> hookCalled.set(true));
        assertThat(svc.cancelActiveForUser(7L)).isTrue();
        assertThat(hookCalled.get()).isTrue();
        assertThat(svc.isCancelled(second)).isFalse(); // cleaned up after release

        AiConcurrencyLockService.LockHandle third = svc.tryAcquire(7L, "中止后立即重试");
        assertThat(third).isNotNull();
        svc.release(third);
    }

    @Test
    @SuppressWarnings("unchecked")
    void lockStoresAndInspectsPageAndVideoContextWithoutDefaultingToDiagnose() {
        AtomicBoolean held = new AtomicBoolean(false);
        RLock mockLock = mock(RLock.class);
        when(redissonClient.getLock("lock:ai:7")).thenReturn(mockLock);
        when(mockLock.isLocked()).thenAnswer(inv -> held.get());
        when(mockLock.tryLockAsync(anyLong(), anyLong(), any(TimeUnit.class), anyLong())).thenAnswer(inv -> {
            RFuture<Boolean> f = mock(RFuture.class);
            boolean ok = held.compareAndSet(false, true);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(ok));
            return f;
        });
        when(mockLock.unlockAsync(anyLong())).thenAnswer(inv -> {
            held.set(false);
            RFuture<Void> f = mock(RFuture.class);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(null));
            return f;
        });

        AiConcurrencyLockService svc = new AiConcurrencyLockService(redissonClient, redisTemplate);

        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("视频单段代码生成")).isEqualTo("video");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("视频分镜脚本")).isEqualTo("studio");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("生成选题建议")).isEqualTo("planning");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("评估新想法")).isEqualTo("idea");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("AI 资料起草")).isEqualTo("studio");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("AI 诊断")).isEqualTo("diagnose");
        assertThat(AiConcurrencyLockService.inferPageFromTaskLabel("未知自定义任务")).isEmpty();

        AiConcurrencyLockService.LockHandle videoHandle = svc.tryAcquire(
                7L,
                "视频单段代码生成",
                "video",
                600L,
                Map.of("jobId", "vjob_123", "projectId", "vproj_456", "sceneId", "vsc_789")
        );
        Map<String, Object> info = svc.inspectLock(7L);
        assertThat(info).isNotNull();
        assertThat(info.get("kind")).isEqualTo("active");
        assertThat(info.get("taskLabel")).isEqualTo("视频单段代码生成");
        assertThat(info.get("page")).isEqualTo("video");
        assertThat(info.get("jobId")).isEqualTo("vjob_123");
        assertThat(info.get("projectId")).isEqualTo("vproj_456");
        assertThat(info.get("sceneId")).isEqualTo("vsc_789");
        svc.release(videoHandle);

        AiConcurrencyLockService.LockHandle unknownHandle = svc.tryAcquire(7L, "未知后台任务");
        Map<String, Object> unknownInfo = svc.inspectLock(7L);
        assertThat(unknownInfo).isNotNull();
        assertThat(unknownInfo.get("page")).isEqualTo("");
        svc.release(unknownHandle);
    }

    @Test
    @SuppressWarnings("unchecked")
    void dailyBudgetPreDeductBlocksWhenOverLimitAndSettlesAccurately() {
        OrdoProperties props = new OrdoProperties("tok", null, null, null, null);
        AiDailyBudgetService budget = new AiDailyBudgetService(redisTemplate, props);

        assertThat(AiDailyBudgetService.cnyToHao(new BigDecimal("5.0000"))).isEqualTo(50_000L);
        assertThat(AiDailyBudgetService.haoToCny(123L)).isEqualByComparingTo("0.0123");

        // Simulate Lua returning allowed=0 (daily limit reached)
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any()))
                .thenReturn(List.of(0L, 50_000L, 0L));

        assertThatThrownBy(() -> budget.preDeduct(9L, new BigDecimal("5.00"), new BigDecimal("5.00")))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException ae = (ApiException) ex;
                    assertThat(ae.getStatus()).isEqualTo(HttpStatus.BAD_REQUEST);
                    assertThat(ae.getCode()).isEqualTo("DAILY_LIMIT_REACHED");
                });

        // Simulate Lua returning allowed=1 with reserved=500 hao
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any()))
                .thenReturn(List.of(1L, 1_500L, 500L));
        AiDailyBudgetService.BudgetReservation res = budget.preDeduct(9L, new BigDecimal("5.00"), new BigDecimal("0.10"));
        assertThat(res.reservedHao()).isEqualTo(500L);

        // Simulate Lua settle returning 1080 hao (refunded 420 hao)
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any()))
                .thenReturn(1_080L);
        long after = budget.settle(res, new BigDecimal("0.0080"));
        assertThat(after).isEqualTo(1_080L);
    }

    @Test
    void tryAcquireRollsBackAndClearsStaleMetaOnRedisFailureAndReleaseSurvivesInterrupt() {
        AtomicBoolean held = new AtomicBoolean(false);
        RLock mockLock = mockLockWithHeldFlag(held);
        when(redissonClient.getLock("lock:ai:88")).thenReturn(mockLock);

        // C-012: stale jobId left in metaKey before a new non-video lock must be cleared
        hashStore.put("lock:ai:meta:88", new HashMap<>(Map.of("jobId", "stale_job", "token", "old")));
        AiConcurrencyLockService svc = new AiConcurrencyLockService(redissonClient, redisTemplate);
        AiConcurrencyLockService.LockHandle h1 = svc.tryAcquire(88L, "AI 资料起草");
        Map<String, Object> info1 = svc.inspectLock(88L);
        assertThat(info1).isNotNull();
        assertThat(info1).doesNotContainKey("jobId");

        // C-014: release still unlocks Redisson even when thread is already interrupted and metadata lookup throws
        HashOperations<String, Object, Object> hashOps = redisTemplate.opsForHash();
        when(hashOps.get("lock:ai:meta:88", "token")).thenThrow(new RuntimeException("Lettuce interrupted"));
        Thread.currentThread().interrupt();
        try {
            svc.release(h1);
            assertThat(held.get()).isFalse();
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
        } finally {
            Thread.interrupted(); // clear test thread interrupt flag
        }

        // C-012: metadata write failure must roll back local state and unlock Redisson
        doAnswer(inv -> {
            throw new RuntimeException("Redis OOM");
        }).when(hashOps).putAll(anyString(), anyMap());
        assertThatThrownBy(() -> svc.tryAcquire(88L, "AI 资料起草"))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getStatus())
                .isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(held.get()).isFalse();
        assertThat(svc.inspectLock(88L)).isNull();
    }

    @Test
    void asyncSseLockDoesNotInterruptAcquiringThreadOnCancel() {
        AtomicBoolean held = new AtomicBoolean(false);
        RLock mockLock = mockLockWithHeldFlag(held);
        when(redissonClient.getLock("lock:ai:99")).thenReturn(mockLock);

        AiConcurrencyLockService svc = new AiConcurrencyLockService(redissonClient, redisTemplate);
        AtomicReference<AiConcurrencyLockService.LockHandle> holder = new AtomicReference<>();
        AtomicBoolean acquiringThreadInterrupted = new AtomicBoolean(false);
        Thread simulatedTomcatThread = new Thread(() -> {
            holder.set(svc.tryAcquireAsync(99L, "AI 资料起草", "studio"));
            try {
                Thread.sleep(250);
            } catch (InterruptedException ex) {
                acquiringThreadInterrupted.set(true);
            }
        });
        simulatedTomcatThread.start();
        while (holder.get() == null) {
            Thread.yield();
        }
        AtomicBoolean hookCalled = new AtomicBoolean(false);
        svc.registerCancelHook(holder.get(), () -> hookCalled.set(true));
        assertThat(svc.cancelActiveForUser(99L)).isTrue();
        assertThat(hookCalled.get()).isTrue();
        assertThat(held.get()).isFalse();
        try {
            simulatedTomcatThread.join(1000);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        assertThat(acquiringThreadInterrupted.get()).isFalse();
        // Second cancel after release is a no-op
        assertThat(svc.cancelActiveForUser(99L)).isFalse();
        svc.release(holder.get());
    }

    @Test
    void preDeductForDayPinsRedisKeyToSuppliedDbDayAndSettlePreservesAbsentKey() {
        OrdoProperties props = new OrdoProperties("tok", null, null, null, null);
        AiDailyBudgetService budget = new AiDailyBudgetService(redisTemplate, props);

        AtomicReference<List<String>> capturedKeys = new AtomicReference<>();
        AtomicReference<RedisScript<?>> capturedScript = new AtomicReference<>();
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any())).thenAnswer(inv -> {
            capturedScript.set(inv.getArgument(0));
            capturedKeys.set(inv.getArgument(1));
            return List.of(1L, 500L, 500L);
        });

        AiDailyBudgetService.BudgetReservation res = budget.preDeductForDay(
                12L,
                new BigDecimal("5.00"),
                "2026-12-31",
                new BigDecimal("0.00")
        );
        assertThat(res.dbDayKey()).isEqualTo("2026-12-31");
        assertThat(res.redisDayKey()).isEqualTo("20261231");
        assertThat(capturedKeys.get()).containsExactly("budget:ai:12:20261231");
        assertThat(capturedScript.get().getScriptAsString()).contains("math.max(tonumber(raw) or 0, baseline)");

        AtomicReference<RedisScript<?>> settleScript = new AtomicReference<>();
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any())).thenAnswer(inv -> {
            settleScript.set(inv.getArgument(0));
            return 0L;
        });
        budget.settle(res, new BigDecimal("0.05"));
        assertThat(settleScript.get().getScriptAsString()).contains("if not raw then");
    }

    @SuppressWarnings("unchecked")
    private RLock mockLockWithHeldFlag(AtomicBoolean held) {
        RLock mockLock = mock(RLock.class);
        when(mockLock.isLocked()).thenAnswer(inv -> held.get());
        when(mockLock.tryLockAsync(anyLong(), anyLong(), any(TimeUnit.class), anyLong())).thenAnswer(inv -> {
            RFuture<Boolean> f = mock(RFuture.class);
            boolean ok = held.compareAndSet(false, true);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(ok));
            return f;
        });
        when(mockLock.unlockAsync(anyLong())).thenAnswer(inv -> {
            held.set(false);
            RFuture<Void> f = mock(RFuture.class);
            when(f.toCompletableFuture()).thenReturn(CompletableFuture.completedFuture(null));
            return f;
        });
        return mockLock;
    }
}
