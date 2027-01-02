package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;

import static com.ordo.modules.video.VideoExecutionSupport.stringVal;

/**
 * Background video job runtime: tracked executor pool, cooperative cancellation,
 * SSE progress publishing with terminal-cancel guard, and internal callback verification.
 */
@Component
public class VideoJobRuntime {

    private static final Logger log = LoggerFactory.getLogger(VideoJobRuntime.class);

    private final VideoRepository repository;
    private final VideoProgressHub progressHub;
    private final OrdoProperties properties;
    private final ConcurrentHashMap<String, RunningVideoJob> activeJobs = new ConcurrentHashMap<>();
    private final ExecutorService videoJobExecutor = Executors.newFixedThreadPool(4, r -> {
        Thread t = new Thread(r, "ordo-video-job");
        t.setDaemon(true);
        return t;
    });

    public VideoJobRuntime(
            VideoRepository repository,
            VideoProgressHub progressHub,
            OrdoProperties properties
    ) {
        this.repository = repository;
        this.progressHub = progressHub;
        this.properties = properties;
    }

    @PreDestroy
    public void shutdownExecutor() {
        videoJobExecutor.shutdownNow();
    }

    RunningVideoJob getActiveJob(String jobId) {
        if (jobId == null || jobId.isBlank()) {
            return null;
        }
        return activeJobs.get(jobId);
    }

    public Map<String, Object> getJobSnapshot(long userId, String jobId) {
        return repository.findJob(userId, jobId)
                .orElseThrow(() -> ApiException.notFound("渲染任务不存在。"));
    }

    public Map<String, Object> findActiveJob(long userId) {
        List<Map.Entry<String, RunningVideoJob>> candidates = new ArrayList<>();
        for (Map.Entry<String, RunningVideoJob> entry : activeJobs.entrySet()) {
            RunningVideoJob running = entry.getValue();
            if (running != null && running.userId == userId && !running.cancelled.get()) {
                candidates.add(entry);
            }
        }
        candidates.sort((a, b) -> Long.compare(b.getValue().createdAtMs, a.getValue().createdAtMs));

        Map<String, Object> activeJob = null;
        for (Map.Entry<String, RunningVideoJob> entry : candidates) {
            Optional<Map<String, Object>> snapOpt = repository.findJob(userId, entry.getKey());
            if (snapOpt.isEmpty()) continue;
            Map<String, Object> snap = new LinkedHashMap<>(snapOpt.get());
            String status = stringVal(snap.get("status"));
            if ("DONE".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
                continue;
            }
            snap.put("taskLabel", videoJobTaskLabel(stringVal(snap.get("jobType"))));
            activeJob = snap;
            break;
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("activeJob", activeJob);
        return out;
    }

    static String videoJobTaskLabel(String jobType) {
        return switch (jobType == null ? "" : jobType.trim().toUpperCase()) {
            case "STYLE_PREVIEW" -> "项目设置与预览同步";
            case "SCENE_CODE" -> "视频单段代码生成";
            case "GENERATE_ALL" -> "视频全片并发生成";
            case "PROP_LIBRARY" -> "视频本片专属道具生成";
            case "PROP_SYNC_SCENES" -> "视频道具同步重绘";
            case "SCENE_VLM_REFINE" -> "视频VLM看图精修";
            case "FINAL_MUX" -> "视频成片导出";
            default -> "视频制作任务";
        };
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> handleInternalCallback(String providedToken, String jobId, Map<String, Object> body) {
        if (!verifyInternalToken(providedToken)) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Unauthorized internal callback");
        }
        String status = stringVal(body.get("status")).isBlank() ? "RUNNING" : stringVal(body.get("status"));
        int progress = body.get("progress") instanceof Number n ? n.intValue() : 0;
        String error = stringVal(body.get("errorMessage"));
        Map<String, Object> result = body.get("result") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        repository.updateJobStatus(jobId, status, progress, error, result);
        emitProgress(jobId, status, progress, stringVal(body.get("message")), result);
        return Map.of("ok", true);
    }

    public Map<String, Object> cancelJob(long userId, String jobId, AiConcurrencyLockService lockService) {
        // Verify job ownership first (strict multi-tenant isolation)
        repository.findJob(userId, jobId)
                .orElseThrow(() -> ApiException.notFound("渲染任务不存在或无权操作。"));
        boolean cancelled = cancelRunningVideoJobOnly(userId, jobId);
        if (lockService != null) {
            boolean lockCancelled = lockService.cancelActiveForUser(userId);
            cancelled = cancelled || lockCancelled;
        }
        return Map.of("ok", true, "jobId", jobId, "cancelled", cancelled);
    }

    boolean cancelRunningVideoJobOnly(long userId, String jobId) {
        if (jobId == null || jobId.isBlank()) {
            return false;
        }
        boolean cancelled = false;
        RunningVideoJob running = activeJobs.get(jobId);
        if (running != null && running.userId == userId) {
            boolean firstCancel = running.cancelled.compareAndSet(false, true);
            if (running.future != null) {
                running.future.cancel(true);
            }
            for (Future<?> cf : running.childFutures) {
                cf.cancel(true);
            }
            cancelled = firstCancel || running.cancelled.get();
        }
        Optional<Map<String, Object>> snapOpt = repository.findJob(userId, jobId);
        if (snapOpt.isPresent()) {
            Map<String, Object> snap = snapOpt.get();
            String currentStatus = stringVal(snap.get("status"));
            if (!"DONE".equals(currentStatus) && !"FAILED".equals(currentStatus) && !"CANCELLED".equals(currentStatus)) {
                markJobCancelled(jobId, Map.of("projectId", stringVal(snap.get("projectId")), "sceneId", stringVal(snap.get("sceneId"))));
                cancelled = true;
            }
        }
        return cancelled;
    }

    void submitTrackedJob(String jobId, long userId, Runnable task) {
        RunningVideoJob tracker = new RunningVideoJob(userId);
        activeJobs.put(jobId, tracker);
        Future<?> future = videoJobExecutor.submit(() -> {
            try {
                task.run();
            } finally {
                activeJobs.remove(jobId, tracker);
            }
        });
        tracker.future = future;
        if (tracker.cancelled.get()) {
            future.cancel(true);
        }
    }

    boolean isJobCancelled(String jobId) {
        if (jobId == null || jobId.isBlank()) return false;
        RunningVideoJob running = activeJobs.get(jobId);
        return running != null && running.cancelled.get();
    }

    void checkJobNotCancelled(String jobId) {
        if (isJobCancelled(jobId) || Thread.currentThread().isInterrupted()) {
            Thread.interrupted();
            throw new ApiException(HttpStatus.REQUEST_TIMEOUT, "已停止生成，原有画面已保留。", "USER_CANCELLED");
        }
    }

    boolean isCancelledException(Throwable ex) {
        Throwable cur = ex;
        while (cur != null) {
            if (cur instanceof ApiException ae && "USER_CANCELLED".equals(ae.getCode())) return true;
            if (cur instanceof PythonWorkflowException pwe && "USER_CANCELLED".equals(pwe.getCode())) return true;
            if (cur instanceof InterruptedException || cur instanceof java.util.concurrent.CancellationException) return true;
            cur = cur.getCause();
        }
        return false;
    }

    void markJobCancelled(String jobId, Map<String, Object> data) {
        if (jobId == null || jobId.isBlank()) return;
        Thread.interrupted();
        Map<String, Object> payload = new LinkedHashMap<>(data != null ? data : Map.of());
        payload.put("cancelled", true);
        try {
            repository.updateJobStatus(jobId, "CANCELLED", 100, "已由用户停止生成，原有画面已保留。", payload);
        } catch (Exception ex) {
            log.warn("Failed to mark job {} cancelled: {}", jobId, ex.getMessage());
        }
        emitProgress(jobId, "CANCELLED", 100, "已停止生成，原有画面已保留。", payload);
    }

    void emitProgress(String jobId, String status, int progress, String message, Map<String, Object> data) {
        if (isJobCancelled(jobId) && !"CANCELLED".equals(status)) return;
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("jobId", jobId);
        payload.put("status", status);
        payload.put("progress", progress);
        payload.put("message", message != null ? message : "");
        payload.put("data", data != null ? data : Map.of());
        progressHub.publish(jobId, payload);
    }

    private boolean verifyInternalToken(String provided) {
        String expected = properties.internalToken();
        if (provided == null || expected == null || provided.isBlank()) return false;
        return MessageDigest.isEqual(
                provided.getBytes(StandardCharsets.UTF_8),
                expected.getBytes(StandardCharsets.UTF_8)
        );
    }

    static final class RunningVideoJob {
        final long userId;
        final long createdAtMs = System.currentTimeMillis();
        final AtomicBoolean cancelled = new AtomicBoolean(false);
        final List<Future<?>> childFutures = new CopyOnWriteArrayList<>();
        volatile Future<?> future;

        RunningVideoJob(long userId) {
            this.userId = userId;
        }
    }
}
