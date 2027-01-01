package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.transaction.support.TransactionOperations;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CancellationException;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Future;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_AUDIO_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.inferWorldPresetFromStyle;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoSceneHistoryMemory.isPreviewStyleStale;
import static com.ordo.modules.video.VideoSceneHistoryMemory.preserveQcMetadata;

/**
 * Unified project settings applier (style, subtitle, audio mode, voice, BGM, FPS).
 * Persists all changes atomically inside a transaction (when configured) and executes heavy
 * TTS narration alignment and scene preview re-rendering with bounded concurrency and PIT-0001
 * cancellation guards before every database mutation.
 */
final class VideoSettingsApplyService {

    private static final Logger log = LoggerFactory.getLogger(VideoSettingsApplyService.class);
    private static final int TIMING_RESYNC_MAX_THREADS = 4;

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPlanningService planningService;
    private final VideoPreviewAndStyleService previewService;
    private final ThreadPoolExecutor timingResyncExecutor;
    private volatile TransactionOperations transactionOperations;

    VideoSettingsApplyService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPlanningService planningService,
            VideoPreviewAndStyleService previewService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.planningService = planningService;
        this.previewService = previewService;
        this.timingResyncExecutor = createTimingResyncExecutor();
    }

    private static ThreadPoolExecutor createTimingResyncExecutor() {
        ThreadPoolExecutor exec = new ThreadPoolExecutor(
                TIMING_RESYNC_MAX_THREADS,
                TIMING_RESYNC_MAX_THREADS,
                30L,
                TimeUnit.SECONDS,
                new LinkedBlockingQueue<>(),
                r -> {
                    Thread t = new Thread(r, "ordo-video-timing");
                    t.setDaemon(true);
                    return t;
                }
        );
        exec.allowCoreThreadTimeOut(true);
        return exec;
    }

    void setTransactionOperations(TransactionOperations transactionOperations) {
        this.transactionOperations = transactionOperations;
    }

    void shutdown() {
        timingResyncExecutor.shutdownNow();
    }

    Map<String, Object> applyProjectSettings(long userId, String projectId, Map<String, Object> body) {
        return applySettingsInternal(userId, projectId, body, true, false, true, true);
    }

    /**
     * Backward-compatible wrapper for PUT /api/video/projects/{id}/style (0-token instant style switch).
     */
    Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> scoped = new LinkedHashMap<>();
        scoped.put("styleId", body != null ? body.get("styleId") : "");
        if (body != null && body.containsKey("previewSceneId")) {
            scoped.put("previewSceneId", body.get("previewSceneId"));
        }
        return applySettingsInternal(userId, projectId, scoped, true, true, false, false);
    }

    /**
     * Backward-compatible wrapper for PUT /api/video/projects/{id}/settings (audio / voice / BGM / subtitle / FPS).
     */
    Map<String, Object> updateProjectSettings(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> scoped = new LinkedHashMap<>();
        if (body != null) {
            for (String key : List.of("audioMode", "voiceId", "bgmId", "bgmBpm", "bgmBeatOffsetMs", "targetFps", "subtitleStyle")) {
                if (body.containsKey(key)) scoped.put(key, body.get(key));
            }
        }
        return applySettingsInternal(userId, projectId, scoped, false, false, true, false);
    }

    private Map<String, Object> applySettingsInternal(
            long userId,
            String projectId,
            Map<String, Object> body,
            boolean rerenderTargetPreview,
            boolean forceStyleWrite,
            boolean allowFullRemux,
            boolean includeAsyncFlag
    ) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        Map<String, Object> req = body != null ? body : Map.of();

        // 1. Validate & resolve visual style
        String currentStyleId = stringVal(project.get("styleId")).trim();
        String currentPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        boolean styleProvided = req.containsKey("styleId");
        String nextStyleId = currentStyleId;
        Map<String, Object> chosenStyle = null;
        if (styleProvided) {
            String rawStyle = stringVal(req.get("styleId")).trim();
            nextStyleId = (rawStyle.isEmpty() || "none".equalsIgnoreCase(rawStyle)) ? "" : rawStyle;
            if (!nextStyleId.isEmpty()) {
                chosenStyle = repository.findStyleAccessible(userId, nextStyleId)
                        .orElseThrow(() -> ApiException.badRequest("所选风格不存在或无权使用。"));
            }
        }
        boolean styleChanged = styleProvided && (forceStyleWrite || !nextStyleId.equals(currentStyleId));
        String nextWorldPreset = (styleChanged && chosenStyle != null)
                ? inferWorldPresetFromStyle(chosenStyle, currentPreset)
                : currentPreset;

        // 2. Validate & resolve audioMode / voiceId / bgmId / targetFps / subtitleStyle
        String currentAudio = stringVal(project.get("audioMode")).isBlank() ? "cinema_sfx" : stringVal(project.get("audioMode"));
        String nextAudio = req.containsKey("audioMode") && !stringVal(req.get("audioMode")).isBlank()
                ? stringVal(req.get("audioMode")).trim()
                : currentAudio;
        if (!VALID_AUDIO_MODES.contains(nextAudio)) {
            throw ApiException.badRequest("audioMode 必须为 cinema_sfx、beat_sync、narrated 或 silent。");
        }

        int currentFps = project.get("targetFps") instanceof Number n ? n.intValue() : 60;
        int nextFps = req.get("targetFps") instanceof Number n ? n.intValue() : currentFps;
        if (!PHASE12_ALLOWED_FPS.contains(nextFps)) {
            throw ApiException.badRequest("默认导出帧率仅支持 30fps 或 60fps。");
        }

        String currentVoiceId = VideoCinemaOptions.normalizeVoiceId(project.get("voiceId"));
        String nextVoiceId = currentVoiceId;
        if (req.containsKey("voiceId")) {
            String rawVoice = stringVal(req.get("voiceId")).trim();
            if (!VideoCinemaOptions.VALID_VOICE_IDS.contains(rawVoice)) {
                throw ApiException.badRequest("不支持的配音声线。");
            }
            nextVoiceId = rawVoice;
        }
        boolean voiceChanged = !nextVoiceId.equals(currentVoiceId);

        String currentBgmId = stringVal(project.get("bgmId")).trim();
        String rawBgmId = req.containsKey("bgmId") ? stringVal(req.get("bgmId")).trim() : currentBgmId;
        String nextBgmId = (rawBgmId.isEmpty() || "none".equalsIgnoreCase(rawBgmId)) ? "" : rawBgmId;
        if ("silent".equals(nextAudio) || "cinema_sfx".equals(nextAudio)) {
            nextBgmId = "";
        } else if ("beat_sync".equals(nextAudio) && nextBgmId.isEmpty()) {
            nextBgmId = "pulse-minimal-120";
        }
        int bgmBpm = req.get("bgmBpm") instanceof Number n
                ? Math.max(60, Math.min(200, n.intValue()))
                : (project.get("bgmBpm") instanceof Number n ? n.intValue() : 120);
        int bgmOffset = req.get("bgmBeatOffsetMs") instanceof Number n
                ? Math.max(0, n.intValue())
                : (project.get("bgmBeatOffsetMs") instanceof Number n ? n.intValue() : 0);
        if (!nextBgmId.isEmpty()) {
            var userBgm = repository.findUserBgm(userId, nextBgmId);
            if (userBgm.isPresent()) {
                bgmBpm = ((Number) userBgm.get().get("bpm")).intValue();
                bgmOffset = ((Number) userBgm.get().get("beatOffsetMs")).intValue();
            } else if (!VideoAssetService.isBuiltinBgmId(nextBgmId)) {
                throw ApiException.badRequest("所选配乐不存在或无权使用。");
            }
        }

        String currentSubtitleStyle = VideoCinemaOptions.resolveSubtitleStyle(null, project);
        if (req.containsKey("subtitleStyle")
                && !VideoCinemaOptions.VALID_SUBTITLE_STYLES.contains(stringVal(req.get("subtitleStyle")).trim().toLowerCase())) {
            throw ApiException.badRequest("不支持的电影字幕样式。");
        }
        String nextSubtitleStyle = req.containsKey("subtitleStyle")
                ? VideoCinemaOptions.resolveSubtitleStyle(req, project)
                : currentSubtitleStyle;
        boolean subtitleStyleChanged = !nextSubtitleStyle.equals(currentSubtitleStyle);
        boolean audioChanged = !nextAudio.equals(currentAudio) || !nextBgmId.equals(currentBgmId) || voiceChanged;
        boolean fpsChanged = nextFps != currentFps;
        boolean needNarrationResync = "narrated".equals(nextAudio) && (voiceChanged || !"narrated".equals(currentAudio));

        // 3. Identify target scene & persist all DB fields atomically up front (<50ms)
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        String previewSceneId = stringVal(req.get("previewSceneId")).trim();
        Map<String, Object> targetScene = null;
        if (rerenderTargetPreview && !previewSceneId.isBlank()) {
            targetScene = allScenes.stream()
                    .filter(s -> previewSceneId.equals(s.get("id")) && !stringVal(s.get("codeContent")).isBlank())
                    .findFirst().orElse(null);
        }
        if (rerenderTargetPreview && targetScene == null) {
            targetScene = allScenes.stream()
                    .filter(s -> !stringVal(s.get("codeContent")).isBlank())
                    .findFirst().orElse(null);
        }
        String targetSceneId = targetScene != null ? stringVal(targetScene.get("id")) : "";
        boolean visualRefreshNeeded = styleChanged || subtitleStyleChanged || needNarrationResync;

        final String dbStyleId = nextStyleId.isEmpty() ? null : nextStyleId;
        final Map<String, Object> finalChosenStyle = chosenStyle;
        final String finalNextWorldPreset = nextWorldPreset;
        final String finalNextAudio = nextAudio;
        final String finalNextBgmId = nextBgmId;
        final int finalBgmBpm = bgmBpm;
        final int finalBgmOffset = bgmOffset;
        final int finalNextFps = nextFps;
        final String finalNextVoiceId = nextVoiceId;
        final String finalNextSubtitleStyle = nextSubtitleStyle;
        final boolean writeSettingsRow = audioChanged || subtitleStyleChanged || fpsChanged
                || (!rerenderTargetPreview && !forceStyleWrite);

        runInTransaction(() -> {
            if (styleChanged) {
                if (finalChosenStyle != null && !finalNextWorldPreset.equals(currentPreset)) {
                    repository.updateProjectStyle(userId, projectId, dbStyleId, finalNextWorldPreset);
                } else {
                    repository.updateProjectStyle(userId, projectId, dbStyleId);
                }
            }
            if (writeSettingsRow) {
                repository.updateProjectSettings(
                        userId, projectId, finalNextAudio, finalNextBgmId,
                        finalBgmBpm, finalBgmOffset, finalNextFps, audioChanged || subtitleStyleChanged
                );
            }
            if (voiceChanged) {
                repository.updateProjectVoice(userId, projectId, finalNextVoiceId);
            }
            if (subtitleStyleChanged) {
                Map<String, Object> nextFactBundle = new LinkedHashMap<>(toStringKeyMap(project.get("factBundle")));
                nextFactBundle.put("subtitleStyle", finalNextSubtitleStyle);
                String projStatus = stringVal(project.get("status")).isBlank() ? "DRAFT" : stringVal(project.get("status"));
                if ("RENDERED".equals(projStatus)) projStatus = "STORYBOARD_READY";
                repository.updateProjectFactsAndStatus(userId, projectId, nextFactBundle, projStatus);
            }
            if (visualRefreshNeeded) {
                for (Map<String, Object> sc : allScenes) {
                    String scId = stringVal(sc.get("id"));
                    if (scId.equals(targetSceneId) || stringVal(sc.get("codeContent")).isBlank()) continue;
                    if (!rerenderTargetPreview && !subtitleStyleChanged) continue;
                    markScenePreviewStale(userId, sc);
                }
            }
        });

        boolean needScenePreviewRerender = rerenderTargetPreview && visualRefreshNeeded && !targetSceneId.isBlank();
        boolean allScenesReady = !allScenes.isEmpty() && allScenes.stream().allMatch(
                s -> (!stringVal(s.get("previewClipUrl")).isBlank() || !stringVal(s.get("renderedClipUrl")).isBlank())
                        && !isPreviewStyleStale(s)
        );
        boolean needFullPreviewRemux = allowFullRemux && !needScenePreviewRerender && (audioChanged || subtitleStyleChanged) && allScenesReady;
        boolean hasHeavyWork = (needNarrationResync && !allScenes.isEmpty()) || needScenePreviewRerender || needFullPreviewRemux;
        boolean async = includeAsyncFlag && Boolean.TRUE.equals(req.get("async"));

        if (!hasHeavyWork) {
            Map<String, Object> detail = new LinkedHashMap<>(planningService.getProjectDetail(userId, projectId));
            if (includeAsyncFlag) detail.put("async", false);
            return detail;
        }

        final String finalTargetSceneId = targetSceneId;
        final Map<String, Object> finalTargetScene = targetScene;
        final String finalStyleId = nextStyleId;
        final boolean doNarration = needNarrationResync && !allScenes.isEmpty();
        final boolean doScenePreview = needScenePreviewRerender;
        final boolean doFullMux = allowFullRemux && (needFullPreviewRemux || audioChanged || subtitleStyleChanged || styleChanged);

        if (async) {
            String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
            String traceId = currentTraceId();
            repository.insertJob(jobId, userId, projectId, finalTargetSceneId.isBlank() ? null : finalTargetSceneId, "STYLE_PREVIEW", nextFps);
            support.emitProgress(jobId, "QUEUED", 5, "已保存项目设置，正在排队刷新预览…", Map.of("projectId", projectId));
            support.submitTrackedJob(jobId, userId, () -> {
                MDC.put("traceId", traceId);
                try {
                    String warning = runHeavyApplyPipeline(
                            userId, projectId, project, finalTargetSceneId, finalTargetScene,
                            finalStyleId, finalChosenStyle, finalNextWorldPreset, finalNextSubtitleStyle,
                            finalNextVoiceId, finalBgmBpm, finalBgmOffset,
                            doNarration, doScenePreview, doFullMux, jobId
                    );
                    if (support.isJobCancelled(jobId)) {
                        support.markJobCancelled(jobId, Map.of("projectId", projectId));
                        return;
                    }
                    Map<String, Object> result = new LinkedHashMap<>();
                    result.put("projectId", projectId);
                    if (!warning.isBlank()) result.put("previewWarning", warning);
                    String doneMsg = warning.isBlank() ? "项目设置已生效，当前预览已更新" : warning;
                    repository.updateJobStatus(jobId, "DONE", 100, "", result);
                    support.emitProgress(jobId, "DONE", 100, doneMsg, result);
                } catch (Exception ex) {
                    if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                        support.markJobCancelled(jobId, Map.of("projectId", projectId));
                    } else {
                        String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "应用项目设置失败。";
                        repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                        support.emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId));
                    }
                } finally {
                    MDC.clear();
                }
            });
            Map<String, Object> detail = new LinkedHashMap<>(planningService.getProjectDetail(userId, projectId));
            detail.put("async", true);
            detail.put("jobId", jobId);
            return detail;
        }

        String warning = runHeavyApplyPipeline(
                userId, projectId, project, finalTargetSceneId, finalTargetScene,
                finalStyleId, finalChosenStyle, finalNextWorldPreset, finalNextSubtitleStyle,
                finalNextVoiceId, finalBgmBpm, finalBgmOffset,
                doNarration, doScenePreview, doFullMux, null
        );
        Map<String, Object> detail = new LinkedHashMap<>(planningService.getProjectDetail(userId, projectId));
        if (includeAsyncFlag) detail.put("async", false);
        if (!warning.isBlank()) detail.put("previewWarning", warning);
        return detail;
    }

    private void runInTransaction(Runnable action) {
        TransactionOperations tx = this.transactionOperations;
        if (tx != null) {
            tx.executeWithoutResult(status -> action.run());
        } else {
            action.run();
        }
    }

    private String runHeavyApplyPipeline(
            long userId,
            String projectId,
            Map<String, Object> baseProject,
            String targetSceneId,
            Map<String, Object> fallbackTargetScene,
            String styleId,
            Map<String, Object> chosenStyle,
            String worldPreset,
            String subtitleStyle,
            String voiceId,
            int bgmBpm,
            int bgmOffset,
            boolean doNarration,
            boolean doScenePreview,
            boolean doFullMux,
            String jobId
    ) {
        if (doNarration) {
            if (jobId != null) {
                support.emitProgress(jobId, "RUNNING", 12, "正在并行生成配音与字幕时轴…", Map.of("projectId", projectId));
            }
            resyncNarratedScenesTimingParallel(userId, projectId, voiceId, bgmBpm, bgmOffset, jobId, targetSceneId);
        }
        if (jobId != null && support.isJobCancelled(jobId)) return "";

        String previewWarning = "";
        if (doScenePreview && !targetSceneId.isBlank()) {
            if (jobId != null) {
                support.emitProgress(jobId, "RUNNING", doNarration ? 56 : 28, "正在按新设置重绘当前段落预览（0 Token）…", Map.of("projectId", projectId));
            }
            Map<String, Object> latestProject = new LinkedHashMap<>(repository.findProject(userId, projectId).orElse(baseProject));
            Map<String, Object> latestFactBundle = new LinkedHashMap<>(toStringKeyMap(latestProject.get("factBundle")));
            latestFactBundle.put("subtitleStyle", subtitleStyle);
            latestProject.put("factBundle", latestFactBundle);
            Map<String, Object> latestScene = repository.findScene(userId, targetSceneId).orElse(fallbackTargetScene);
            if (latestScene != null && !stringVal(latestScene.get("codeContent")).isBlank()) {
                String aspectRatio = stringVal(latestProject.get("aspectRatio")).isBlank() ? "16:9" : stringVal(latestProject.get("aspectRatio"));
                Map<String, Object> resolvedStyle = chosenStyle != null
                        ? chosenStyle
                        : support.resolveStyleForProject(userId, styleId, worldPreset);
                try {
                    Map<String, Object> pPayload = VideoPreviewAndStyleService.buildPreviewPayload(
                            userId, projectId, latestProject, latestScene, aspectRatio, resolvedStyle, 30
                    );
                    Map<String, Object> prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
                    // PIT-0001: re-check cancellation immediately after long Python render before mutating DB
                    if (jobId != null && support.isJobCancelled(jobId)) return "";
                    if (prevRes != null && Boolean.TRUE.equals(prevRes.get("ok"))) {
                        Map<String, Object> mergedQc = new LinkedHashMap<>(preserveQcMetadata(
                                latestScene,
                                toStringKeyMap(prevRes.get("qcReport"))
                        ));
                        mergedQc.remove("previewStyleStale");
                        repository.updateScenePreviewOnly(
                                userId,
                                targetSceneId,
                                prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                                stringVal(prevRes.get("contactSheetUrl")),
                                stringVal(prevRes.get("blindContactSheetUrl")),
                                stringVal(prevRes.get("previewClipUrl")),
                                mergedQc
                        );
                    }
                } catch (Exception ex) {
                    if (jobId != null && (support.isJobCancelled(jobId) || support.isCancelledException(ex))) {
                        throw ex instanceof RuntimeException re ? re : new RuntimeException(ex);
                    }
                    log.warn("applyProjectSettings preview re-render failed project={} scene={}: {}", projectId, targetSceneId, ex.getMessage());
                    previewWarning = "设置已保存，但重绘当前段预览失败（可手动点击单段重新预览）。";
                }
            }
        }
        if (jobId != null && support.isJobCancelled(jobId)) return "";

        if (doFullMux) {
            if (jobId != null) {
                support.emitProgress(jobId, "RUNNING", 88, "正在检查并同步整片音画预览…", Map.of("projectId", projectId));
            }
            previewService.tryAutoStitchFullPreview(userId, projectId);
        }
        return previewWarning;
    }

    void resyncNarratedScenesTimingParallel(
            long userId,
            String projectId,
            String voiceId,
            int bgmBpm,
            int bgmOffset,
            String jobId,
            String skipStaleSceneId
    ) {
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) return;
        int total = scenes.size();
        String traceId = currentTraceId();
        AtomicInteger doneCount = new AtomicInteger(0);
        VideoExecutionSupport.RunningVideoJob parentTracker = support.getActiveJob(jobId);
        List<Future<?>> futures = new ArrayList<>();
        try {
            for (Map<String, Object> sc : scenes) {
                String scId = stringVal(sc.get("id"));
                if (scId.isBlank()) continue;
                Future<?> fut = timingResyncExecutor.submit(() -> {
                    if (jobId != null && support.isJobCancelled(jobId)) return;
                    MDC.put("traceId", traceId);
                    try {
                        Map<String, Object> tPayload = new LinkedHashMap<>();
                        tPayload.put("userId", userId);
                        tPayload.put("projectId", projectId);
                        tPayload.put("sceneId", scId);
                        tPayload.put("audioMode", "narrated");
                        tPayload.put("narration", stringVal(sc.get("narration")));
                        tPayload.put("beatCount", sc.getOrDefault("beatCount", 8));
                        tPayload.put("bgmBpm", bgmBpm);
                        tPayload.put("bgmBeatOffsetMs", bgmOffset);
                        tPayload.put("voiceId", voiceId);
                        tPayload.put("synthesizeTts", true);
                        tPayload.put("subtitles", sc.getOrDefault("subtitles", List.of()));
                        if (sc.get("durationSec") instanceof Number dn && dn.doubleValue() > 0) {
                            tPayload.put("durationSec", dn.doubleValue());
                        }
                        Map<String, Object> refreshed = pythonVideoClient.refreshSceneTiming(tPayload, traceId);
                        // PIT-0001: re-check cancellation right after Python TTS call before mutating DB
                        if (jobId != null && support.isJobCancelled(jobId)) return;
                        if (refreshed != null && Boolean.TRUE.equals(refreshed.get("ok"))) {
                            int durMs = refreshed.get("audioDurationMs") instanceof Number n ? n.intValue() : 14000;
                            int bc = refreshed.get("beatCount") instanceof Number n ? Math.max(4, Math.min(64, n.intValue())) : 8;
                            List<?> beats = refreshed.get("beats") instanceof List<?> l ? l : List.of();
                            List<?> words = refreshed.get("audioWords") instanceof List<?> l ? l : List.of();
                            List<?> samples = refreshed.get("sampleTimes") instanceof List<?> l && !l.isEmpty()
                                    ? l : (sc.get("sampleTimes") instanceof List<?> old ? old : List.of());
                            repository.updateSceneTiming(userId, scId, bc, beats, stringVal(refreshed.get("audioUrl")), durMs, words, samples);
                            if (refreshed.get("subtitles") instanceof List<?> aligned && !aligned.isEmpty()) {
                                repository.updateSceneSubtitles(userId, scId, aligned);
                            }
                            if (!scId.equals(skipStaleSceneId) && !stringVal(sc.get("codeContent")).isBlank()) {
                                markScenePreviewStale(userId, sc);
                            }
                        }
                    } catch (Exception ex) {
                        if (jobId == null || (!support.isJobCancelled(jobId) && !support.isCancelledException(ex))) {
                            log.warn("resyncNarratedScenesTimingParallel failed project={} scene={}: {}", projectId, scId, ex.getMessage());
                        }
                    } finally {
                        int finished = doneCount.incrementAndGet();
                        if (jobId != null && !support.isJobCancelled(jobId)) {
                            int pct = 14 + (int) Math.round((finished * 34.0) / total);
                            support.emitProgress(
                                    jobId, "RUNNING", Math.min(48, pct),
                                    "正在并行对齐配音与字幕时轴（" + finished + "/" + total + " 段）…",
                                    Map.of("projectId", projectId)
                            );
                        }
                        MDC.clear();
                    }
                });
                futures.add(fut);
                if (parentTracker != null) {
                    parentTracker.childFutures.add(fut);
                }
            }
            for (Future<?> f : futures) {
                if (jobId != null && support.isJobCancelled(jobId)) {
                    f.cancel(true);
                    continue;
                }
                try {
                    f.get();
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    cancelRemaining(futures);
                    break;
                } catch (CancellationException ce) {
                    log.debug("resyncNarratedScenesTimingParallel cancelled project={}", projectId);
                } catch (ExecutionException ee) {
                    log.warn("resyncNarratedScenesTimingParallel worker error project={}: {}", projectId,
                            ee.getCause() != null ? ee.getCause().getMessage() : ee.getMessage());
                }
            }
        } finally {
            if (parentTracker != null) {
                parentTracker.childFutures.removeAll(futures);
            }
        }
    }

    private static void cancelRemaining(List<Future<?>> futures) {
        for (Future<?> f : futures) {
            f.cancel(true);
        }
    }

    private void markScenePreviewStale(long userId, Map<String, Object> sc) {
        Map<String, Object> staleQc = new LinkedHashMap<>(toStringKeyMap(sc.get("qcReport")));
        staleQc.put("previewStyleStale", true);
        String st = stringVal(sc.get("status")).isBlank() ? "CODE_READY" : stringVal(sc.get("status"));
        repository.updateSceneQcStatus(userId, stringVal(sc.get("id")), st, staleQc);
    }

    private static Map<String, Object> toStringKeyMap(Object raw) {
        Map<String, Object> out = new LinkedHashMap<>();
        if (raw instanceof Map<?, ?> m) {
            for (Map.Entry<?, ?> entry : m.entrySet()) {
                if (entry.getKey() != null) {
                    out.put(String.valueOf(entry.getKey()), entry.getValue());
                }
            }
        }
        return out;
    }
}
