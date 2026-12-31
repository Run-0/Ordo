package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.modules.connection.service.ConnectionService;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.buildVideoLockMeta;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;

/**
 * Coordinates parallel full-film scene generation (with batch-level Redisson concurrency lock)
 * and final 30fps/60fps MP4 + SRT rendering and lossless FFmpeg muxing.
 */
final class VideoBatchAndExportService {

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoSceneCodeService sceneCodeService;
    private final VideoPreviewAndStyleService previewService;

    VideoBatchAndExportService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoSceneCodeService sceneCodeService,
            VideoPreviewAndStyleService previewService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.sceneCodeService = sceneCodeService;
        this.previewService = previewService;
    }

    Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再生成画面。");
        }
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        boolean sampleApproved = Boolean.TRUE.equals(project.get("sampleApproved"));
        boolean sampleOnly = body != null && Boolean.TRUE.equals(body.get("sampleOnly"));
        boolean skipSampleGate = body != null && Boolean.TRUE.equals(body.get("skipSampleGate"));
        if (!sampleOnly && !sampleApproved && scenes.size() > 1) {
            if (skipSampleGate) {
                repository.updateProjectSampleApproved(userId, projectId, true);
            } else {
                throw new ApiException(
                        HttpStatus.CONFLICT,
                        "请先生成并验收第 1 段试片，点击「画风满意，生成全片」后再解锁后续段落。",
                        "SAMPLE_APPROVAL_REQUIRED"
                );
            }
        }
        if (!sampleOnly && scenes.size() > 1 && !stringVal(scenes.get(0).get("codeContent")).isBlank()) {
            VideoCinemaOptions.persistPilotStyleAnchorIfPresent(repository, userId, projectId, project, scenes.get(0));
        }
        List<Map<String, Object>> targetScenes = sampleOnly ? List.of(scenes.get(0)) : scenes;

        boolean force = body != null && Boolean.TRUE.equals(body.get("force"));
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        support.resolveOptionalVlmPayload(userId, body);
        String vlmProviderId = body != null ? stringVal(body.get("vlmProviderId")).trim() : "";
        String vlmModel = body != null ? stringVal(body.get("vlmModel")).trim() : "";

        if (async) {
            String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
            String traceId = currentTraceId();
            repository.insertJob(jobId, userId, projectId, sampleOnly ? stringVal(targetScenes.get(0).get("id")) : null, "GENERATE_ALL", 30);
            support.emitProgress(jobId, "QUEUED", 2, sampleOnly ? "已创建首段样片生成任务…" : "已创建全片生成任务，正在排队启动…", Map.of("projectId", projectId));
            support.submitTrackedJob(jobId, userId, () -> {
                MDC.put("traceId", traceId);
                try {
                    runGenerateAllScenesInternal(userId, projectId, targetScenes, force, useLlm, vlmProviderId, vlmModel, sampleOnly, jobId);
                } catch (Exception ex) {
                    if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                        support.markJobCancelled(jobId, Map.of("projectId", projectId));
                    } else {
                        String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "生成画面失败。";
                        repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                        support.emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                    }
                } finally {
                    MDC.clear();
                }
            });
            return Map.of("ok", true, "async", true, "jobId", jobId, "sampleOnly", sampleOnly);
        }

        int generatedCount = runGenerateAllScenesInternal(userId, projectId, targetScenes, force, useLlm, vlmProviderId, vlmModel, sampleOnly, null);
        return Map.of(
                "ok", true,
                "sampleOnly", sampleOnly,
                "generatedCount", generatedCount,
                "scenes", repository.listScenes(userId, projectId).stream().map(support::signSceneUrls).toList()
        );
    }

    private int runGenerateAllScenesInternal(
            long userId,
            String projectId,
            List<Map<String, Object>> scenes,
            boolean force,
            boolean useLlm,
            String vlmProviderId,
            String vlmModel,
            boolean sampleOnly,
            String jobId
    ) {
        int total = scenes.size();
        List<Integer> pendingIndices = new ArrayList<>();
        for (int i = 0; i < total; i++) {
            Map<String, Object> sc = scenes.get(i);
            boolean needsCode = stringVal(sc.get("codeContent")).isBlank()
                    || "DRAFT".equalsIgnoreCase(stringVal(sc.get("status")));
            if (force || needsCode) {
                pendingIndices.add(i);
            } else if (jobId != null) {
                int pct = 5 + (int) Math.round((i / (double) Math.max(1, total)) * 90.0);
                support.emitProgress(jobId, "RUNNING", pct, "第 " + (i + 1) + "/" + total + " 段命中已有画面缓存", Map.of("sceneId", stringVal(sc.get("id"))));
            }
        }

        int generatedCount = (sampleOnly || pendingIndices.size() <= 1)
                ? runScenesSequentially(userId, scenes, pendingIndices, total, useLlm, vlmProviderId, vlmModel, sampleOnly, jobId)
                : runScenesInParallelBatch(userId, projectId, scenes, pendingIndices, total, useLlm, vlmProviderId, vlmModel, jobId);

        String previewVideoUrl = "";
        if (!sampleOnly) {
            if (jobId != null) {
                repository.updateJobStatus(jobId, "RUNNING", 96, "", Map.of("projectId", projectId));
                support.emitProgress(jobId, "RUNNING", 96, "正在 1 秒无损瞬拼 30fps 整片预览…", Map.of("projectId", projectId));
            }
            previewVideoUrl = previewService.tryAutoStitchFullPreview(userId, projectId);
        }
        if (jobId != null) {
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("generatedCount", generatedCount);
            result.put("totalScenes", total);
            result.put("sampleOnly", sampleOnly);
            result.put("previewVideoUrl", previewVideoUrl);
            repository.updateJobStatus(jobId, "DONE", 100, "", result);
            String doneMsg = sampleOnly
                    ? "第 1 段样片与 6 帧拼图已就绪，请验收后放行全片"
                    : "全部 " + total + " 段预览与整片预览已就绪";
            support.emitProgress(jobId, "DONE", 100, doneMsg, result);
        }
        return generatedCount;
    }

    private int runScenesSequentially(
            long userId,
            List<Map<String, Object>> scenes,
            List<Integer> pendingIndices,
            int total,
            boolean useLlm,
            String vlmProviderId,
            String vlmModel,
            boolean sampleOnly,
            String jobId
    ) {
        int generatedCount = 0;
        for (int idx : pendingIndices) {
            support.checkJobNotCancelled(jobId);
            Map<String, Object> sc = scenes.get(idx);
            String scId = stringVal(sc.get("id"));
            int pct = 5 + (int) Math.round((idx / (double) Math.max(1, total)) * 90.0);
            if (jobId != null) {
                repository.updateJobStatus(jobId, "RUNNING", pct, "", Map.of("currentScene", idx + 1, "totalScenes", total));
                String label = sampleOnly
                        ? "正在生成第 1 段样片代码、6 帧拼图与预览…"
                        : "正在生成第 " + (idx + 1) + "/" + total + " 段代码与 30fps 预览…";
                support.emitProgress(jobId, "RUNNING", pct, label, Map.of("sceneId", scId, "currentScene", idx + 1, "totalScenes", total));
            }
            Map<String, Object> subBody = buildSubBody(useLlm, vlmProviderId, vlmModel);
            sceneCodeService.generateSceneCodeInternal(userId, scId, subBody, jobId, false);
            generatedCount++;
            if (jobId != null) {
                int donePct = 5 + (int) Math.round(((idx + 1) / (double) Math.max(1, total)) * 90.0);
                String doneLabel = "第 " + (idx + 1) + "/" + total + " 段代码与 30fps 预览已就绪";
                repository.updateJobStatus(jobId, "RUNNING", donePct, "", Map.of("completedScene", idx + 1, "totalScenes", total));
                support.emitProgress(jobId, "RUNNING", donePct, doneLabel, Map.of("sceneId", scId, "completedScene", idx + 1, "totalScenes", total));
            }
        }
        return generatedCount;
    }

    private int runScenesInParallelBatch(
            long userId,
            String projectId,
            List<Map<String, Object>> scenes,
            List<Integer> pendingIndices,
            int total,
            boolean useLlm,
            String vlmProviderId,
            String vlmModel,
            String jobId
    ) {
        // Hold the single per-user Redisson lock at the batch level,
        // then run up to 2 scenes concurrently on a dedicated bounded pool (never starving videoJobExecutor).
        support.checkJobNotCancelled(jobId);
        ConnectionService connectionService = support.getConnectionService();
        AiConcurrencyLockService lockService = support.getLockService();
        boolean hasBatchVlm = !vlmProviderId.isBlank() && !vlmModel.isBlank();
        boolean needOuterLock = (useLlm || hasBatchVlm) && connectionService != null && lockService != null;
        long batchLockSec = Math.min(2400L, Math.max(1200L, pendingIndices.size() * 240L));
        AiConcurrencyLockService.LockHandle batchLock = needOuterLock
                ? lockService.tryAcquire(userId, "视频全片并发生成", "video", batchLockSec, buildVideoLockMeta(jobId, projectId, null))
                : null;
        if (batchLock != null && jobId != null && !jobId.isBlank()) {
            lockService.registerCancelHook(batchLock, () -> support.cancelRunningVideoJobOnly(userId, jobId));
        }
        String batchTraceId = currentTraceId();
        ExecutorService batchPool = Executors.newFixedThreadPool(2, r -> {
            Thread t = new Thread(r, "ordo-video-batch");
            t.setDaemon(true);
            return t;
        });
        List<Future<?>> batchFutures = new CopyOnWriteArrayList<>();
        VideoExecutionSupport.RunningVideoJob parentTracker = support.getActiveJob(jobId);
        try {
            boolean lockHeldByBatch = batchLock != null;

            int cachedCount = total - pendingIndices.size();
            AtomicInteger completedCounter = new AtomicInteger(cachedCount);
            AtomicInteger generatedCounter = new AtomicInteger(0);
            AtomicReference<Throwable> firstFailure = new AtomicReference<>();

            if (jobId != null) {
                int initPct = 10 + (int) Math.round((cachedCount / (double) Math.max(1, total)) * 82.0);
                repository.updateJobStatus(jobId, "RUNNING", initPct, "", Map.of("completedScene", cachedCount, "totalScenes", total));
                support.emitProgress(
                        jobId,
                        "RUNNING",
                        initPct,
                        "正在以 2 并发加速生成剩余 " + pendingIndices.size() + " 段代码与 30fps 预览…",
                        Map.of("projectId", projectId, "pendingScenes", pendingIndices.size(), "totalScenes", total)
                );
            }

            for (int idx : pendingIndices) {
                Map<String, Object> sc = scenes.get(idx);
                String scId = stringVal(sc.get("id"));
                final int sceneNumber = idx + 1;
                Future<?> f = batchPool.submit(() -> {
                    MDC.put("traceId", batchTraceId);
                    try {
                        if (firstFailure.get() != null) return;
                        support.checkJobNotCancelled(jobId);
                        if (jobId != null) {
                            int curDone = completedCounter.get();
                            int pct = 10 + (int) Math.round((curDone / (double) Math.max(1, total)) * 82.0);
                            support.emitProgress(
                                    jobId,
                                    "RUNNING",
                                    pct,
                                    "正在并行生成第 " + sceneNumber + "/" + total + " 段代码与 30fps 预览…",
                                    Map.of("sceneId", scId, "currentScene", sceneNumber, "totalScenes", total)
                            );
                        }
                        Map<String, Object> subBody = buildSubBody(useLlm, vlmProviderId, vlmModel);
                        sceneCodeService.generateSceneCodeInternal(userId, scId, subBody, jobId, lockHeldByBatch);
                        support.checkJobNotCancelled(jobId);
                        generatedCounter.incrementAndGet();
                        int doneNow = completedCounter.incrementAndGet();
                        if (jobId != null) {
                            int donePct = 10 + (int) Math.round((doneNow / (double) Math.max(1, total)) * 82.0);
                            String doneLabel = "第 " + sceneNumber + "/" + total + " 段代码与 30fps 预览已就绪（已完成 " + doneNow + "/" + total + "）";
                            repository.updateJobStatus(jobId, "RUNNING", donePct, "", Map.of("completedScene", doneNow, "totalScenes", total));
                            support.emitProgress(jobId, "RUNNING", donePct, doneLabel, Map.of("sceneId", scId, "completedScene", doneNow, "totalScenes", total));
                        }
                    } catch (Throwable ex) {
                        if (firstFailure.compareAndSet(null, ex)) {
                            for (Future<?> sibling : batchFutures) {
                                sibling.cancel(true);
                            }
                        }
                    } finally {
                        MDC.clear();
                    }
                });
                batchFutures.add(f);
                if (parentTracker != null) {
                    parentTracker.childFutures.add(f);
                    if (parentTracker.cancelled.get()) {
                        f.cancel(true);
                    }
                }
            }

            for (Future<?> f : batchFutures) {
                try {
                    f.get();
                } catch (ExecutionException ex) {
                    firstFailure.compareAndSet(null, ex.getCause() != null ? ex.getCause() : ex);
                } catch (java.util.concurrent.CancellationException ex) {
                    if (support.isJobCancelled(jobId)) {
                        firstFailure.compareAndSet(null, ex);
                    }
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    firstFailure.compareAndSet(null, ex);
                }
            }

            support.checkJobNotCancelled(jobId);
            Throwable err = firstFailure.get();
            if (err != null) {
                if (support.isCancelledException(err)) {
                    support.checkJobNotCancelled(jobId);
                    throw new ApiException(HttpStatus.REQUEST_TIMEOUT, "已停止生成，原有画面已保留。", "USER_CANCELLED");
                }
                if (err instanceof ApiException ae) throw ae;
                if (err instanceof RuntimeException re) throw re;
                throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, err.getMessage() != null ? err.getMessage() : "全片并发生成失败。");
            }
            return generatedCounter.get();
        } finally {
            for (Future<?> f : batchFutures) {
                f.cancel(true);
            }
            if (parentTracker != null) {
                parentTracker.childFutures.removeAll(batchFutures);
            }
            batchPool.shutdownNow();
            if (batchLock != null) {
                lockService.release(batchLock);
            }
        }
    }

    Map<String, Object> renderProject(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再导出视频。");
        }

        int fps = body != null && body.get("fps") instanceof Number n
                ? n.intValue()
                : ((Number) project.get("targetFps")).intValue();
        if (!PHASE12_ALLOWED_FPS.contains(fps)) {
            throw ApiException.badRequest("当前阶段仅支持 30fps 或 60fps 导出。");
        }

        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        String rawOverride = body != null ? stringVal(body.get("audioModeOverride")).trim().toLowerCase() : "";
        String audioModeOverride = "silent".equals(rawOverride) ? "silent" : "";
        boolean hideSubtitles = body != null && Boolean.TRUE.equals(body.get("hideSubtitles"));
        support.resolveOptionalVlmPayload(userId, body);
        String vlmProviderId = body != null ? stringVal(body.get("vlmProviderId")).trim() : "";
        String vlmModel = body != null ? stringVal(body.get("vlmModel")).trim() : "";
        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        repository.insertJob(jobId, userId, projectId, null, "FINAL_MUX", fps);

        if (async) {
            String traceId = currentTraceId();
            support.emitProgress(jobId, "QUEUED", 2, "已创建 " + fps + "fps 导出任务，正在排队启动…", Map.of("projectId", projectId));
            support.submitTrackedJob(jobId, userId, () -> {
                MDC.put("traceId", traceId);
                try {
                    executeRenderProject(userId, projectId, project, scenes, fps, jobId, vlmProviderId, vlmModel, audioModeOverride, hideSubtitles, useLlm);
                } catch (Exception ex) {
                    if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                        support.markJobCancelled(jobId, Map.of("projectId", projectId));
                    } else {
                        String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "成片渲染导出失败。";
                        repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                        support.emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                    }
                } finally {
                    MDC.clear();
                }
            });
            return Map.of("ok", true, "async", true, "jobId", jobId);
        }

        return executeRenderProject(userId, projectId, project, scenes, fps, jobId, vlmProviderId, vlmModel, audioModeOverride, hideSubtitles, useLlm);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> executeRenderProject(
            long userId,
            String projectId,
            Map<String, Object> project,
            List<Map<String, Object>> scenes,
            int fps,
            String jobId,
            String vlmProviderId,
            String vlmModel,
            String audioModeOverride,
            boolean hideSubtitles,
            boolean useLlm
    ) {
        try {
            String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
            String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
            Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
            support.emitProgress(jobId, "RUNNING", 5, "正在检查各段缓存并启动原生 Skia 渲染…", Map.of("projectId", projectId));
            List<Map<String, Object>> muxScenes = new ArrayList<>();
            int total = scenes.size();
            for (int i = 0; i < total; i++) {
                support.checkJobNotCancelled(jobId);
                Map<String, Object> scene = scenes.get(i);
                String sceneId = stringVal(scene.get("id"));
                // Generate code automatically if scene hasn't compiled yet or storyboard/recipe was edited (DRAFT)
                boolean needsCode = stringVal(scene.get("codeContent")).isBlank()
                        || "DRAFT".equalsIgnoreCase(stringVal(scene.get("status")));
                if (needsCode) {
                    int genPct = 8 + (int) Math.round((i / (double) total) * 35.0);
                    repository.updateJobStatus(jobId, "RUNNING", genPct, "", Map.of("sceneId", sceneId));
                    support.emitProgress(jobId, "RUNNING", genPct, "第 " + (i + 1) + "/" + total + " 段待重绘，正在调用大模型编写动效…", Map.of("sceneId", sceneId));
                    Map<String, Object> subBody = buildSubBody(useLlm, vlmProviderId, vlmModel);
                    Map<String, Object> genOut = sceneCodeService.generateSceneCodeInternal(userId, sceneId, subBody, jobId, false);
                    scene = (Map<String, Object>) genOut.get("scene");
                }

                // Cache hit check: reuse rendered_clip_url if already rendered at target fps (bypass when exporting clean subtitle-free clips)
                String clipUrl = stringVal(scene.get("renderedClipUrl"));
                int renderedFps = ((Number) scene.getOrDefault("renderedFps", 0)).intValue();
                if (hideSubtitles || clipUrl.isBlank() || renderedFps != fps) {
                    int pct = 20 + (int) Math.round(((i + 0.5) / total) * 62.0);
                    repository.updateJobStatus(jobId, "RUNNING", pct, "", Map.of("sceneId", sceneId));
                    support.emitProgress(jobId, "RUNNING", pct, "正在 Skia 渲染第 " + (i + 1) + "/" + total + " 幕 (" + fps + "fps)…", Map.of("sceneId", sceneId));
                    Map<String, Object> rPayload = new LinkedHashMap<>();
                    rPayload.put("userId", userId);
                    rPayload.put("projectId", projectId);
                    rPayload.put("sceneId", sceneId);
                    rPayload.put("code", scene.get("codeContent"));
                    rPayload.put("aspectRatio", aspectRatio);
                    rPayload.put("durationSec", scene.get("durationSec"));
                    rPayload.put("fps", fps);
                    rPayload.put("beats", scene.getOrDefault("beats", List.of()));
                    rPayload.put("subtitles", scene.getOrDefault("subtitles", List.of()));
                    rPayload.put("styleMeta", VideoCinemaOptions.enrichStyleMeta(style, project));
                    rPayload.put("audioMode", project.get("audioMode"));
                    rPayload.put("hideSubtitles", hideSubtitles);
                    String sharedVisualCode = VideoCinemaOptions.extractSharedVisualCode(project);
                    if (!sharedVisualCode.isBlank()) {
                        rPayload.put("sharedVisualCode", sharedVisualCode);
                    }
                    Map<String, Object> renderRes = pythonVideoClient.renderScene(rPayload, currentTraceId());
                    support.checkJobNotCancelled(jobId);
                    clipUrl = stringVal(renderRes.get("renderedClipUrl"));
                    if (!hideSubtitles) {
                        repository.updateSceneRenderedClip(userId, sceneId, clipUrl, fps);
                    }
                }

                Map<String, Object> muxScene = new LinkedHashMap<>(scene);
                muxScene.put("renderedClipUrl", clipUrl);
                muxScenes.add(muxScene);
            }

            support.checkJobNotCancelled(jobId);
            repository.updateJobStatus(jobId, "RUNNING", 86, "", Map.of("projectId", projectId));
            support.emitProgress(jobId, "RUNNING", 86, "正在通过 FFmpeg -c:v copy 无损拼接与混音…", Map.of("projectId", projectId));
            Map<String, Object> muxPayload = new LinkedHashMap<>();
            muxPayload.put("userId", userId);
            muxPayload.put("projectId", projectId);
            String effectiveAudioMode = (audioModeOverride != null && !audioModeOverride.isBlank())
                    ? audioModeOverride
                    : stringVal(project.get("audioMode"));
            boolean isSilentVariant = "silent".equals(audioModeOverride) || hideSubtitles;
            muxPayload.put("audioMode", effectiveAudioMode);
            muxPayload.put("silentExport", isSilentVariant);
            muxPayload.put("worldPreset", worldPreset);
            String bgmId = "silent".equals(effectiveAudioMode) ? "" : stringVal(project.get("bgmId"));
            muxPayload.put("bgmId", bgmId);
            if (!bgmId.isEmpty()) {
                repository.findUserBgm(userId, bgmId).ifPresent(b -> muxPayload.put("bgmPath", b.get("filePath")));
            }
            muxPayload.put("bgmBpm", project.get("bgmBpm"));
            muxPayload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
            muxPayload.put("scenes", muxScenes);

            support.checkJobNotCancelled(jobId);
            Map<String, Object> muxRes = pythonVideoClient.muxProject(muxPayload, currentTraceId());
            support.checkJobNotCancelled(jobId);
            String videoUrl = stringVal(muxRes.get("outputVideoUrl"));
            String srtUrl = stringVal(muxRes.get("outputSrtUrl"));
            if (!isSilentVariant) {
                repository.updateProjectOutput(userId, projectId, videoUrl, srtUrl, "RENDERED");
            }

            String signedVideoUrl = support.signMediaUrl(videoUrl);
            String signedSrtUrl = support.signMediaUrl(srtUrl);
            Map<String, Object> finalResult = new LinkedHashMap<>();
            finalResult.put("outputVideoUrl", signedVideoUrl);
            finalResult.put("outputSrtUrl", signedSrtUrl);
            finalResult.put("fps", fps);
            finalResult.put("losslessVideoCopy", true);
            finalResult.put("silentExport", isSilentVariant);
            repository.updateJobStatus(jobId, "DONE", 100, "", finalResult);
            support.emitProgress(
                    jobId,
                    "DONE",
                    100,
                    isSilentVariant ? "无字幕纯静音版 MP4 已导出（未覆盖主成片）" : "1080p 成片已导出完成",
                    finalResult
            );

            return Map.of(
                    "ok", true,
                    "jobId", jobId,
                    "outputVideoUrl", signedVideoUrl,
                    "outputSrtUrl", signedSrtUrl,
                    "silentExport", isSilentVariant,
                    "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
            );
        } catch (PythonWorkflowException ex) {
            if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                support.markJobCancelled(jobId, Map.of("projectId", projectId));
                throw new ApiException(HttpStatus.REQUEST_TIMEOUT, "已停止导出，原有成片已保留。", "USER_CANCELLED");
            }
            repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            support.emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        } catch (ApiException ex) {
            if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                support.markJobCancelled(jobId, Map.of("projectId", projectId));
                throw ex;
            }
            repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            support.emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of());
            throw ex;
        } catch (RuntimeException ex) {
            if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                support.markJobCancelled(jobId, Map.of("projectId", projectId));
                throw new ApiException(HttpStatus.REQUEST_TIMEOUT, "已停止导出，原有成片已保留。", "USER_CANCELLED");
            }
            String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "成片渲染导出失败。";
            repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
            support.emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
            throw ex;
        }
    }

    private static Map<String, Object> buildSubBody(boolean useLlm, String vlmProviderId, String vlmModel) {
        Map<String, Object> subBody = new LinkedHashMap<>();
        subBody.put("useLlm", useLlm);
        if (vlmProviderId != null && !vlmProviderId.isBlank() && vlmModel != null && !vlmModel.isBlank()) {
            subBody.put("vlmProviderId", vlmProviderId);
            subBody.put("vlmModel", vlmModel);
        }
        return subBody;
    }
}
