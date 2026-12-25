package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.modules.connection.service.ConnectionService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_SCENE_STATUSES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_VISUAL_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.buildVideoLockMeta;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.extractAppliedInstruction;
import static com.ordo.modules.video.VideoExecutionSupport.inferWorldPresetFromStyle;
import static com.ordo.modules.video.VideoExecutionSupport.resolveContentTrack;
import static com.ordo.modules.video.VideoExecutionSupport.resolveVisualMode;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;

/**
 * Orchestrates scene animation code generation, version rollback/deletion, QC dismissal,
 * 0-token preview & style switching, VLM visual refinement, parallel batch generation,
 * and final MP4/SRT muxing.
 */
@Service
public class VideoRenderOrchestrator {

    private static final Logger log = LoggerFactory.getLogger(VideoRenderOrchestrator.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPlanningService planningService;

    public VideoRenderOrchestrator(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPlanningService planningService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.planningService = planningService;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        if (!async) {
            return generateSceneCodeInternal(userId, sceneId, body, null);
        }

        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        // Validate optional VLM config before creating a job row so invalid input leaves zero orphan jobs
        support.resolveOptionalVlmPayload(userId, body);

        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        String traceId = currentTraceId();
        Map<String, Object> bodyCopy = body != null ? new LinkedHashMap<>(body) : new LinkedHashMap<>();
        boolean isPartial = !Boolean.FALSE.equals(bodyCopy.get("preserveExistingCode"))
                && !stringVal(bodyCopy.get("instruction")).isBlank()
                && !stringVal(scene.get("codeContent")).isBlank();

        repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_CODE", 30);
        support.emitProgress(
                jobId,
                "QUEUED",
                5,
                isPartial ? "已创建局部微调任务，正在调用模型修补代码…" : "已创建单段画面生成任务，正在调用模型与渲染预览…",
                Map.of("projectId", projectId, "sceneId", sceneId)
        );
        support.submitTrackedJob(jobId, userId, () -> {
            MDC.put("traceId", traceId);
            try {
                support.checkJobNotCancelled(jobId);
                support.emitProgress(
                        jobId,
                        "RUNNING",
                        15,
                        isPartial ? "正在局部精修代码、执行质检与 30fps 预览编码…" : "正在生成单段动画代码、6 帧拼图与 30fps 预览…",
                        Map.of("projectId", projectId, "sceneId", sceneId)
                );
                Map<String, Object> result = generateSceneCodeInternal(userId, sceneId, bodyCopy, jobId);
                support.checkJobNotCancelled(jobId);
                Map<String, Object> updatedScene = result.get("scene") instanceof Map<?, ?> m
                        ? (Map<String, Object>) m
                        : support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
                String previewWarning = stringVal(result.get("previewWarning"));
                tryAutoStitchFullPreview(userId, projectId);
                Map<String, Object> donePayload = new LinkedHashMap<>();
                donePayload.put("scene", updatedScene);
                if (!previewWarning.isBlank()) {
                    donePayload.put("previewWarning", previewWarning);
                }
                repository.updateJobStatus(jobId, "DONE", 100, "", donePayload);
                Map<String, Object> evtData = new LinkedHashMap<>();
                evtData.put("projectId", projectId);
                evtData.put("sceneId", sceneId);
                evtData.put("status", stringVal(updatedScene.get("status")));
                if (!previewWarning.isBlank()) {
                    evtData.put("previewWarning", previewWarning);
                }
                support.emitProgress(
                        jobId,
                        "DONE",
                        100,
                        previewWarning.isBlank() ? "单段代码、6 帧拼图与 30fps 预览片已生成" : previewWarning,
                        evtData
                );
            } catch (Exception ex) {
                if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                    support.markJobCancelled(jobId, Map.of("projectId", projectId, "sceneId", sceneId));
                } else {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "单段代码生成失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                    support.emitProgress(jobId, "FAILED", 100, msg, Map.of("projectId", projectId, "sceneId", sceneId));
                }
            } finally {
                MDC.clear();
            }
        });
        return Map.of("ok", true, "async", true, "jobId", jobId, "sceneId", sceneId);
    }

    public Map<String, Object> rollbackSceneCode(long userId, String sceneId) {
        return rollbackSceneCode(userId, sceneId, Map.of());
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> rollbackSceneCode(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        List<Map<String, Object>> history = new ArrayList<>();
        Object rawHist = scene.get("codeHistory");
        if (rawHist instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> m) {
                    history.add((Map<String, Object>) m);
                }
            }
        }
        if (history.isEmpty()) {
            throw ApiException.badRequest("当前段落没有可回退的历史版本。");
        }
        int targetIdx = 0;
        if (body != null && body.get("historyIndex") instanceof Number n) {
            targetIdx = n.intValue();
        }
        if (targetIdx < 0 || targetIdx >= history.size()) {
            throw ApiException.badRequest("所选历史版本不存在。");
        }

        // Non-destructive checkout: record switched-away instruction into M- negative pitfall memory,
        // archive current active version into history (keeping all newer & older versions intact),
        // and promote selected snapshot to active.
        List<String> rejectedMem = new ArrayList<>();
        String currentApplied = extractAppliedInstruction(scene);
        if (!currentApplied.isBlank() && !"初版生成".equals(currentApplied)) {
            rejectedMem.add("用户回退否决: " + truncateText(currentApplied, 140));
        }
        for (String prevNeg : extractRejectedMemory(scene)) {
            if (rejectedMem.size() >= 3) break;
            if (!rejectedMem.contains(prevNeg)) rejectedMem.add(prevNeg);
        }
        if (rejectedMem.size() > 3) {
            rejectedMem = new ArrayList<>(rejectedMem.subList(0, 3));
        }

        Map<String, Object> snap = history.get(targetIdx);
        List<Map<String, Object>> nextHistory = new ArrayList<>();
        String activeCode = stringVal(scene.get("codeContent"));
        if (!activeCode.isBlank()) {
            Map<String, Object> archivedCurrent = new LinkedHashMap<>();
            archivedCurrent.put("codeVersion", scene.getOrDefault("codeVersion", 1));
            archivedCurrent.put("codeContent", activeCode);
            archivedCurrent.put("sfxEvents", scene.getOrDefault("sfxEvents", List.of()));
            archivedCurrent.put("qcReport", scene.getOrDefault("qcReport", Map.of()));
            archivedCurrent.put("previewFrames", scene.getOrDefault("previewFrames", List.of()));
            archivedCurrent.put("contactSheetUrl", stringVal(scene.get("contactSheetUrl")));
            archivedCurrent.put("blindContactSheetUrl", stringVal(scene.get("blindContactSheetUrl")));
            archivedCurrent.put("previewClipUrl", stringVal(scene.get("previewClipUrl")));
            archivedCurrent.put("status", stringVal(scene.get("status")));
            archivedCurrent.put("instruction", currentApplied.isBlank() ? "初版生成" : currentApplied);
            archivedCurrent.put("savedAt", Instant.now().toString());
            nextHistory.add(archivedCurrent);
        }
        for (int i = 0; i < history.size(); i++) {
            if (i == targetIdx) continue;
            if (nextHistory.size() >= 8) break;
            nextHistory.add(history.get(i));
        }

        String restoredStatus = stringVal(snap.get("status")).trim().toUpperCase();
        String status = VALID_SCENE_STATUSES.contains(restoredStatus) ? restoredStatus : "CODE_READY";

        Map<String, Object> restoredQc = new LinkedHashMap<>(
                snap.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
        );
        String snapApplied = stringVal(snap.get("instruction")).trim();
        if (!snapApplied.isBlank()) {
            restoredQc.put("appliedInstruction", snapApplied);
        }
        restoredQc.put("rejectedMemory", rejectedMem);
        restoredQc.remove("previewWarning");

        repository.updateSceneCodeAndPreview(
                userId,
                sceneId,
                stringVal(snap.get("codeContent")),
                snap.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                restoredQc,
                snap.get("previewFrames") instanceof List<?> l ? l : List.of(),
                stringVal(snap.get("contactSheetUrl")),
                stringVal(snap.get("blindContactSheetUrl")),
                stringVal(snap.get("previewClipUrl")),
                status,
                nextHistory
        );
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        tryAutoStitchFullPreview(userId, projectId);
        return Map.of("ok", true, "scene", updatedScene);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> deleteSceneVersion(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        List<Map<String, Object>> history = new ArrayList<>();
        Object rawHist = scene.get("codeHistory");
        if (rawHist instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> m) {
                    history.add((Map<String, Object>) m);
                }
            }
        }
        String target = body != null ? stringVal(body.get("target")).trim().toLowerCase() : "history";
        if ("current".equals(target)) {
            if (history.isEmpty()) {
                throw ApiException.badRequest("当前仅剩唯一版本，不可直接删除当前版。");
            }
            Map<String, Object> promoted = history.get(0);
            List<Map<String, Object>> remaining = new ArrayList<>(history.subList(1, history.size()));
            String promotedStatus = stringVal(promoted.get("status")).trim().toUpperCase();
            String status = VALID_SCENE_STATUSES.contains(promotedStatus) ? promotedStatus : "CODE_READY";
            Map<String, Object> promotedQc = new LinkedHashMap<>(
                    promoted.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
            );
            String snapApplied = stringVal(promoted.get("instruction")).trim();
            if (!snapApplied.isBlank()) {
                promotedQc.put("appliedInstruction", snapApplied);
            }
            List<String> carryNeg = extractRejectedMemory(scene);
            if (!carryNeg.isEmpty()) {
                promotedQc.put("rejectedMemory", carryNeg);
            }
            promotedQc.remove("previewWarning");
            repository.updateSceneCodeAndPreview(
                    userId,
                    sceneId,
                    stringVal(promoted.get("codeContent")),
                    promoted.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                    promotedQc,
                    promoted.get("previewFrames") instanceof List<?> l ? l : List.of(),
                    stringVal(promoted.get("contactSheetUrl")),
                    stringVal(promoted.get("blindContactSheetUrl")),
                    stringVal(promoted.get("previewClipUrl")),
                    status,
                    remaining
            );
            Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
            tryAutoStitchFullPreview(userId, projectId);
            return Map.of("ok", true, "deletedTarget", "current", "scene", updatedScene);
        }

        int targetIdx = body != null && body.get("historyIndex") instanceof Number n ? n.intValue() : -1;
        if (targetIdx < 0 || targetIdx >= history.size()) {
            throw ApiException.badRequest("要删除的历史版本不存在。");
        }
        List<Map<String, Object>> nextHistory = new ArrayList<>(history);
        nextHistory.remove(targetIdx);
        repository.updateSceneCodeHistory(userId, sceneId, nextHistory);
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        return Map.of("ok", true, "deletedTarget", "history", "scene", updatedScene);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> dismissSceneQcWarning(long userId, String sceneId) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        Map<String, Object> qc = new LinkedHashMap<>(
                scene.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
        );
        qc.put("qcDismissed", true);
        qc.put("qcDismissedAt", Instant.now().toString());
        String curStatus = stringVal(scene.get("status")).trim().toUpperCase();
        String nextStatus = "QC_WARN".equals(curStatus) ? "CODE_READY" : (curStatus.isBlank() ? "CODE_READY" : curStatus);
        repository.updateSceneQcStatus(userId, sceneId, nextStatus, qc);
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        return Map.of("ok", true, "scene", updatedScene);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> previewSceneOnly(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String code = stringVal(scene.get("codeContent")).trim();
        if (code.isBlank()) {
            throw ApiException.badRequest("该段落尚未生成画面代码，请先生成画面。");
        }
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        int previewFps = body != null && body.get("previewFps") instanceof Number n
                ? Math.max(10, Math.min(30, n.intValue()))
                : 30;

        Map<String, Object> pPayload = new LinkedHashMap<>();
        pPayload.put("userId", userId);
        pPayload.put("projectId", projectId);
        pPayload.put("sceneId", sceneId);
        pPayload.put("code", code);
        pPayload.put("aspectRatio", aspectRatio);
        pPayload.put("durationSec", scene.getOrDefault("durationSec", 14.0));
        pPayload.put("beats", scene.getOrDefault("beats", List.of()));
        pPayload.put("sampleTimes", scene.getOrDefault("sampleTimes", List.of()));
        pPayload.put("subtitles", scene.getOrDefault("subtitles", List.of()));
        pPayload.put("styleMeta", style.getOrDefault("meta", Map.of()));
        pPayload.put("audioMode", project.get("audioMode"));
        pPayload.put("previewFps", previewFps);

        Map<String, Object> prevRes;
        try {
            prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }

        Map<String, Object> mergedQc = preserveQcMetadata(
                scene,
                prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
        );

        repository.updateScenePreviewOnly(
                userId,
                sceneId,
                prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                stringVal(prevRes.get("contactSheetUrl")),
                stringVal(prevRes.get("blindContactSheetUrl")),
                stringVal(prevRes.get("previewClipUrl")),
                mergedQc
        );
        // If scene was previously QC_WARN only due to a transient preview timeout and Level 1 QC passes now, restore CODE_READY
        if ("QC_WARN".equalsIgnoreCase(stringVal(scene.get("status"))) && !stringVal(prevRes.get("previewClipUrl")).isBlank()) {
            boolean l1Passed = mergedQc.get("level1") instanceof Map<?, ?> l1 && Boolean.TRUE.equals(l1.get("passed"));
            boolean vlmFailed = mergedQc.get("level2Vlm") instanceof Map<?, ?> vlm
                    && !Boolean.TRUE.equals(vlm.get("skipped"))
                    && Boolean.FALSE.equals(vlm.get("passed"));
            if (l1Passed && !vlmFailed) {
                repository.updateSceneQcStatus(userId, sceneId, "CODE_READY", mergedQc);
            }
        }
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        tryAutoStitchFullPreview(userId, projectId);
        return Map.of("ok", true, "scene", updatedScene, "previewFps", previewFps);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> preserveQcMetadata(Map<String, Object> scene, Map<String, Object> freshQc) {
        Map<String, Object> mergedQc = new LinkedHashMap<>(freshQc != null ? freshQc : Map.of());
        mergedQc.remove("previewWarning");
        mergedQc.remove("previewStyleStale");
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> oldQc) {
            for (String key : List.of("userIntent", "isAutoVlmRefine", "qcDismissed", "level2Vlm", "attempts", "qcAttempts")) {
                if (oldQc.containsKey(key) && !mergedQc.containsKey(key)) {
                    mergedQc.put(key, oldQc.get(key));
                }
            }
        }
        String prevApplied = extractAppliedInstruction(scene);
        if (!prevApplied.isBlank()) mergedQc.put("appliedInstruction", prevApplied);
        List<String> prevNeg = extractRejectedMemory(scene);
        if (!prevNeg.isEmpty()) mergedQc.put("rejectedMemory", prevNeg);
        return mergedQc;
    }

    private static boolean isPreviewStyleStale(Map<String, Object> scene) {
        return scene != null
                && scene.get("qcReport") instanceof Map<?, ?> qc
                && Boolean.TRUE.equals(qc.get("previewStyleStale"));
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> generateSceneCodeInternal(long userId, String sceneId, Map<String, Object> body, String parentJobId) {
        return generateSceneCodeInternal(userId, sceneId, body, parentJobId, false);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> generateSceneCodeInternal(
            long userId,
            String sceneId,
            Map<String, Object> body,
            String parentJobId,
            boolean lockHeldByBatch
    ) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));
        // Validate optional VLM config BEFORE creating any job row so invalid input leaves zero orphan jobs
        Map<String, Object> vlmCfg = support.resolveOptionalVlmPayload(userId, body);

        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        String styleId = stringVal(project.get("styleId")).trim();
        Map<String, Object> style = support.resolveStyleForProject(userId, styleId, worldPreset);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        int sceneOrder = ((Number) scene.get("sceneOrder")).intValue();
        String prevSummary = "";
        for (Map<String, Object> other : allScenes) {
            if (((Number) other.get("sceneOrder")).intValue() == sceneOrder - 1) {
                StringBuilder prevSb = new StringBuilder();
                prevSb.append(stringVal(other.get("keyword"))).append("：").append(stringVal(other.get("visualIntent")));
                List<String> prevAppliedList = collectAppliedMemory(other, 2);
                if (!prevAppliedList.isEmpty()) {
                    prevSb.append("｜前段已生效微调：").append(String.join("；", prevAppliedList));
                }
                prevSummary = prevSb.toString();
                break;
            }
        }
        String visualBible = project.get("factBundle") instanceof Map<?, ?> fb ? stringVal(fb.get("visualBible")) : "";

        boolean ownJob = (parentJobId == null || parentJobId.isBlank());
        String jobId = ownJob ? "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12) : parentJobId;
        if (ownJob) {
            repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_CODE", 30);
            support.emitProgress(jobId, "RUNNING", 15, "正在调用大模型手绘 Canvas 2D 动效代码并执行 Skia 质检…", Map.of("sceneId", sceneId));
        }

        Map<String, Object> sceneBrief = new LinkedHashMap<>();
        sceneBrief.put("id", scene.get("id"));
        sceneBrief.put("sceneOrder", sceneOrder);
        sceneBrief.put("shotType", stringVal(scene.get("shotType")));
        sceneBrief.put("cameraMove", stringVal(scene.get("cameraMove")));
        sceneBrief.put("drawMode", stringVal(scene.get("drawMode")));
        sceneBrief.put("stepTag", stringVal(scene.get("stepTag")).isBlank() ? String.format("PART %02d", sceneOrder) : stringVal(scene.get("stepTag")));
        sceneBrief.put("badge", stringVal(scene.get("badge")));
        sceneBrief.put("keyword", stringVal(scene.get("keyword")));
        sceneBrief.put("narration", stringVal(scene.get("narration")));
        sceneBrief.put("visualIntent", stringVal(scene.get("visualIntent")));
        sceneBrief.put("transitionHint", stringVal(scene.get("transitionHint")));
        sceneBrief.put("durationSec", scene.getOrDefault("durationSec", 14.0));
        sceneBrief.put("beats", scene.getOrDefault("beats", List.of()));
        sceneBrief.put("subtitles", scene.getOrDefault("subtitles", List.of()));
        sceneBrief.put("sampleTimes", scene.getOrDefault("sampleTimes", List.of()));
        sceneBrief.put("audioWords", scene.getOrDefault("audioWords", List.of()));

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("sceneId", sceneId);
        payload.put("sceneIndex", Math.max(0, sceneOrder - 1));
        payload.put("totalScenes", Math.max(1, allScenes.size()));
        payload.put("aspectRatio", aspectRatio);
        payload.put("contentTrack", resolveContentTrack(body, project));
        String sceneDrawMode = stringVal(scene.get("drawMode")).trim().toLowerCase();
        String effectiveVisualMode = VALID_VISUAL_MODES.contains(sceneDrawMode) && !"auto".equals(sceneDrawMode)
                ? sceneDrawMode
                : resolveVisualMode(body, project);
        payload.put("visualMode", effectiveVisualMode);
        payload.put("worldPreset", worldPreset);
        payload.put("conceptMetaphors", project.getOrDefault("conceptMetaphors", List.of()));
        payload.put("visualBible", visualBible);
        payload.put("prevSceneSummary", prevSummary);
        payload.put("scene", sceneBrief);
        payload.put("styleSlug", style.get("slug"));
        payload.put("styleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));
        payload.put("audioMode", project.get("audioMode"));
        String instruction = body != null ? stringVal(body.get("instruction")).trim() : "";
        boolean preserveExisting = body == null || !Boolean.FALSE.equals(body.get("preserveExistingCode"));
        String existingCode = stringVal(scene.get("codeContent")).trim();
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        List<Integer> selectedCueIndices = preserveExisting
                ? extractSelectedCueIndices(body, scene)
                : List.of();

        payload.put("instruction", instruction);
        if (!selectedCueIndices.isEmpty()) {
            payload.put("selectedCueIndices", selectedCueIndices);
        }
        if (preserveExisting && !instruction.isBlank() && !existingCode.isBlank()) {
            payload.put("existingCode", existingCode);
            List<String> memPos = collectAppliedMemory(scene, 5);
            if (!memPos.isEmpty()) {
                payload.put("editMemoryPositive", memPos);
            }
            List<String> memNeg = collectNegativeMemory(scene);
            if (!memNeg.isEmpty()) {
                payload.put("editMemoryNegative", memNeg);
            }
        } else {
            List<String> memNeg = collectNegativeMemory(scene);
            if (!memNeg.isEmpty()) {
                payload.put("editMemoryNegative", memNeg);
            }
        }
        if (vlmCfg != null) {
            payload.put("vlmConfig", vlmCfg);
        }

        try {
            support.checkJobNotCancelled(parentJobId);
            Map<String, String> sceneLockMeta = buildVideoLockMeta(jobId, projectId, sceneId);
            Map<String, Object> res = support.runWithOptionalLlmGuard(userId, "视频单段代码生成", useLlm, vlmCfg != null, lockHeldByBatch, sceneLockMeta, jobId, (llmCfg, traceId) -> {
                if (llmCfg != null) payload.put("llmConfig", llmCfg);
                return pythonVideoClient.generateSceneCode(payload, traceId);
            });
            support.checkJobNotCancelled(parentJobId);
            String rawStatus = stringVal(res.get("status")).trim().toUpperCase();
            String status = rawStatus.isBlank()
                    ? "CODE_READY"
                    : (VALID_SCENE_STATUSES.contains(rawStatus) ? rawStatus : "QC_WARN");
            if (!rawStatus.isBlank() && !VALID_SCENE_STATUSES.contains(rawStatus)) {
                log.warn("Unexpected scene status '{}' from Python for scene={}, degrading to QC_WARN", rawStatus, sceneId);
            }
            List<Map<String, Object>> nextHistory = new ArrayList<>();
            if (!existingCode.isBlank()) {
                Map<String, Object> snap = new LinkedHashMap<>();
                snap.put("codeVersion", scene.get("codeVersion"));
                snap.put("codeContent", existingCode);
                snap.put("sfxEvents", scene.getOrDefault("sfxEvents", List.of()));
                snap.put("qcReport", scene.getOrDefault("qcReport", Map.of()));
                snap.put("previewFrames", scene.getOrDefault("previewFrames", List.of()));
                snap.put("contactSheetUrl", stringVal(scene.get("contactSheetUrl")));
                snap.put("blindContactSheetUrl", stringVal(scene.get("blindContactSheetUrl")));
                snap.put("previewClipUrl", stringVal(scene.get("previewClipUrl")));
                snap.put("status", stringVal(scene.get("status")));
                String prevApplied = extractAppliedInstruction(scene);
                snap.put("instruction", prevApplied.isBlank() ? "初版生成" : prevApplied);
                snap.put("savedAt", Instant.now().toString());
                nextHistory.add(snap);
            }
            Object rawHist = scene.get("codeHistory");
            if (rawHist instanceof List<?> oldList) {
                for (Object item : oldList) {
                    if (nextHistory.size() >= 8) break;
                    if (item instanceof Map<?, ?> m) {
                        nextHistory.add((Map<String, Object>) m);
                    }
                }
            }
            Map<String, Object> savedQc = new LinkedHashMap<>(
                    res.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
            );
            String appliedLabel = !instruction.isBlank()
                    ? (preserveExisting ? instruction : "整段重写: " + instruction)
                    : "初版生成";
            savedQc.put("appliedInstruction", truncateText(appliedLabel, 240));
            String previewWarning = stringVal(res.get("previewWarning")).trim();
            if (!previewWarning.isBlank()) {
                savedQc.put("previewWarning", previewWarning);
            }
            List<String> carryNeg = extractRejectedMemory(scene);
            if (!carryNeg.isEmpty()) {
                savedQc.put("rejectedMemory", carryNeg);
            }
            repository.updateSceneCodeAndPreview(
                    userId,
                    sceneId,
                    stringVal(res.get("code")),
                    res.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                    savedQc,
                    res.get("previewFrames") instanceof List<?> l ? l : List.of(),
                    stringVal(res.get("contactSheetUrl")),
                    stringVal(res.get("blindContactSheetUrl")),
                    stringVal(res.get("previewClipUrl")),
                    status,
                    nextHistory
            );
            Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
            if (ownJob) {
                tryAutoStitchFullPreview(userId, projectId);
                Map<String, Object> doneResult = new LinkedHashMap<>();
                doneResult.put("scene", updatedScene);
                if (!previewWarning.isBlank()) doneResult.put("previewWarning", previewWarning);
                repository.updateJobStatus(jobId, "DONE", 100, "", doneResult);
                support.emitProgress(
                        jobId,
                        "DONE",
                        100,
                        previewWarning.isBlank() ? "单段代码、6 帧拼图与 30fps 预览片已生成" : previewWarning,
                        Map.of("sceneId", sceneId, "status", status, "previewWarning", previewWarning)
                );
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("ok", true);
            out.put("jobId", jobId);
            out.put("scene", updatedScene);
            if (!previewWarning.isBlank()) {
                out.put("previewWarning", previewWarning);
            }
            return out;
        } catch (ApiException ex) {
            if (ownJob) {
                repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
                support.emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of("sceneId", sceneId));
            }
            throw ex;
        }
    }

    public Map<String, Object> generateAllScenes(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜，再生成画面。");
        }
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        boolean sampleApproved = Boolean.TRUE.equals(project.get("sampleApproved"));
        boolean sampleOnly = body != null && Boolean.TRUE.equals(body.get("sampleOnly"));
        if (!sampleOnly && "16:9".equals(aspectRatio) && !sampleApproved && scenes.size() > 1) {
            throw new ApiException(
                    HttpStatus.CONFLICT,
                    "请先生成并验收第 1 段 30 秒样片，点击「画风满意，生成全片」后再解锁后续段落。",
                    "SAMPLE_APPROVAL_REQUIRED"
            );
        }
        List<Map<String, Object>> targetScenes = sampleOnly ? List.of(scenes.get(0)) : scenes;

        boolean force = body != null && Boolean.TRUE.equals(body.get("force"));
        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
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

        int generatedCount = 0;
        if (sampleOnly || pendingIndices.size() <= 1) {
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
                Map<String, Object> subBody = new LinkedHashMap<>();
                subBody.put("useLlm", useLlm);
                if (!vlmProviderId.isBlank() && !vlmModel.isBlank()) {
                    subBody.put("vlmProviderId", vlmProviderId);
                    subBody.put("vlmModel", vlmModel);
                }
                generateSceneCodeInternal(userId, scId, subBody, jobId, false);
                generatedCount++;
                if (jobId != null) {
                    int donePct = 5 + (int) Math.round(((idx + 1) / (double) Math.max(1, total)) * 90.0);
                    String doneLabel = "第 " + (idx + 1) + "/" + total + " 段代码与 30fps 预览已就绪";
                    repository.updateJobStatus(jobId, "RUNNING", donePct, "", Map.of("completedScene", idx + 1, "totalScenes", total));
                    support.emitProgress(jobId, "RUNNING", donePct, doneLabel, Map.of("sceneId", scId, "completedScene", idx + 1, "totalScenes", total));
                }
            }
        } else {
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
                            Map<String, Object> subBody = new LinkedHashMap<>();
                            subBody.put("useLlm", useLlm);
                            if (!vlmProviderId.isBlank() && !vlmModel.isBlank()) {
                                subBody.put("vlmProviderId", vlmProviderId);
                                subBody.put("vlmModel", vlmModel);
                            }
                            generateSceneCodeInternal(userId, scId, subBody, jobId, lockHeldByBatch);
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
                    if (err instanceof ApiException ae) {
                        throw ae;
                    }
                    if (err instanceof RuntimeException re) {
                        throw re;
                    }
                    throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, err.getMessage() != null ? err.getMessage() : "全片并发生成失败。");
                }
                generatedCount = generatedCounter.get();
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
        String previewVideoUrl = "";
        if (!sampleOnly) {
            if (jobId != null) {
                repository.updateJobStatus(jobId, "RUNNING", 96, "", Map.of("projectId", projectId));
                support.emitProgress(jobId, "RUNNING", 96, "正在 1 秒无损瞬拼 30fps 整片预览…", Map.of("projectId", projectId));
            }
            previewVideoUrl = tryAutoStitchFullPreview(userId, projectId);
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

    /**
     * Fast (~1s) lossless `-c:v copy` concat of all scenes' 30fps preview clips + audio for full-film preview.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> buildFullPreview(long userId, String projectId) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) {
            throw ApiException.badRequest("请先生成分镜。");
        }
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> activeStyle = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        boolean refreshedAny = false;
        for (Map<String, Object> s : scenes) {
            boolean hasClip = !stringVal(s.get("previewClipUrl")).isBlank() || !stringVal(s.get("renderedClipUrl")).isBlank();
            boolean hasCode = !stringVal(s.get("codeContent")).isBlank();
            if (!hasClip && !hasCode) {
                throw ApiException.badRequest("还有未生成预览画面的分镜，请先点击「一键生成全部画面」。");
            }
            // If project style switched since this scene's preview was rendered (or preview is missing while code exists),
            // refresh this scene's 30fps preview at 0-Token so full-film preview never mixes old and new themes.
            if (hasCode && (!hasClip || isPreviewStyleStale(s))) {
                Map<String, Object> pPayload = new LinkedHashMap<>();
                pPayload.put("userId", userId);
                pPayload.put("projectId", projectId);
                pPayload.put("sceneId", s.get("id"));
                pPayload.put("code", s.get("codeContent"));
                pPayload.put("aspectRatio", aspectRatio);
                pPayload.put("durationSec", s.getOrDefault("durationSec", 14.0));
                pPayload.put("beats", s.getOrDefault("beats", List.of()));
                pPayload.put("sampleTimes", s.getOrDefault("sampleTimes", List.of()));
                pPayload.put("subtitles", s.getOrDefault("subtitles", List.of()));
                pPayload.put("styleMeta", activeStyle.getOrDefault("meta", Map.of()));
                pPayload.put("audioMode", project.get("audioMode"));
                pPayload.put("previewFps", 30);
                try {
                    Map<String, Object> prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
                    if (prevRes != null && Boolean.TRUE.equals(prevRes.get("ok"))) {
                        Map<String, Object> mergedQc = preserveQcMetadata(
                                s,
                                prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                        );
                        repository.updateScenePreviewOnly(
                                userId,
                                stringVal(s.get("id")),
                                prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                                stringVal(prevRes.get("contactSheetUrl")),
                                stringVal(prevRes.get("blindContactSheetUrl")),
                                stringVal(prevRes.get("previewClipUrl")),
                                mergedQc
                        );
                        refreshedAny = true;
                    }
                } catch (PythonWorkflowException ex) {
                    throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
                }
            }
        }
        if (refreshedAny) {
            scenes = repository.listScenes(userId, projectId);
        }
        for (Map<String, Object> s : scenes) {
            if (stringVal(s.get("previewClipUrl")).isBlank() && stringVal(s.get("renderedClipUrl")).isBlank()) {
                throw ApiException.badRequest("还有未生成预览画面的分镜，请先点击「一键生成全部画面」。");
            }
        }
        Map<String, Object> muxPayload = new LinkedHashMap<>();
        muxPayload.put("userId", userId);
        muxPayload.put("projectId", projectId);
        muxPayload.put("audioMode", project.get("audioMode"));
        muxPayload.put("worldPreset", project.getOrDefault("worldPreset", "nocturne"));
        String bgmId = stringVal(project.get("bgmId"));
        muxPayload.put("bgmId", bgmId);
        if (!bgmId.isEmpty()) {
            repository.findUserBgm(userId, bgmId).ifPresent(b -> muxPayload.put("bgmPath", b.get("filePath")));
        }
        muxPayload.put("bgmBpm", project.get("bgmBpm"));
        muxPayload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
        muxPayload.put("scenes", scenes);

        Map<String, Object> res;
        try {
            res = pythonVideoClient.previewMuxProject(muxPayload, currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
        String rawUrl = stringVal(res.get("previewVideoUrl"));
        repository.updateProjectPreviewVideo(userId, projectId, rawUrl);
        String signed = support.signMediaUrl(rawUrl);
        return Map.of(
                "ok", true,
                "previewVideoUrl", signed,
                "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()),
                "scenes", repository.listScenes(userId, projectId).stream().map(support::signSceneUrls).toList()
        );
    }

    private String tryAutoStitchFullPreview(long userId, String projectId) {
        try {
            List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
            if (scenes.isEmpty()) return "";
            boolean allReady = scenes.stream().allMatch(
                    s -> (!stringVal(s.get("previewClipUrl")).isBlank() || !stringVal(s.get("renderedClipUrl")).isBlank())
                            && !isPreviewStyleStale(s)
            );
            if (!allReady) return "";
            Map<String, Object> out = buildFullPreview(userId, projectId);
            return stringVal(out.get("previewVideoUrl"));
        } catch (Exception ignored) {
            return "";
        }
    }

    /**
     * 0-Token instant theme switch: updates project's style_id & world_preset, clears cached final rendered clips,
     * marks other generated scenes' previews as style-stale (auto-refreshed on full-film preview),
     * and re-renders the active scene's 30fps preview with zero LLM tokens.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        String rawStyleId = body != null ? stringVal(body.get("styleId")).trim() : "";
        String styleId = (rawStyleId.isEmpty() || "none".equalsIgnoreCase(rawStyleId)) ? null : rawStyleId;
        String currentPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> chosenStyle = null;
        if (styleId != null) {
            chosenStyle = repository.findStyleAccessible(userId, styleId)
                    .orElseThrow(() -> ApiException.badRequest("所选风格不存在或无权使用。"));
        }
        String nextWorldPreset = chosenStyle != null ? inferWorldPresetFromStyle(chosenStyle, currentPreset) : currentPreset;
        if (chosenStyle != null && !nextWorldPreset.equals(currentPreset)) {
            repository.updateProjectStyle(userId, projectId, styleId, nextWorldPreset);
        } else {
            repository.updateProjectStyle(userId, projectId, styleId);
        }

        String previewSceneId = body != null ? stringVal(body.get("previewSceneId")).trim() : "";
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        Map<String, Object> newStyle = chosenStyle != null
                ? chosenStyle
                : support.resolveStyleForProject(userId, styleId, nextWorldPreset);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        Map<String, Object> targetScene = null;
        if (!previewSceneId.isBlank()) {
            targetScene = allScenes.stream().filter(s -> previewSceneId.equals(s.get("id"))).findFirst().orElse(null);
        }
        if (targetScene == null) {
            targetScene = allScenes.stream().filter(s -> !stringVal(s.get("codeContent")).isBlank()).findFirst().orElse(null);
        }
        String targetSceneId = targetScene != null ? stringVal(targetScene.get("id")) : "";
        for (Map<String, Object> other : allScenes) {
            String otherId = stringVal(other.get("id"));
            if (otherId.equals(targetSceneId) || stringVal(other.get("codeContent")).isBlank()) continue;
            Map<String, Object> staleQc = new LinkedHashMap<>(
                    other.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
            );
            staleQc.put("previewStyleStale", true);
            String otherStatus = stringVal(other.get("status")).isBlank() ? "CODE_READY" : stringVal(other.get("status"));
            repository.updateSceneQcStatus(userId, otherId, otherStatus, staleQc);
        }

        String previewWarning = "";
        if (targetScene != null && !stringVal(targetScene.get("codeContent")).isBlank()) {
            try {
                Map<String, Object> pPayload = new LinkedHashMap<>();
                pPayload.put("userId", userId);
                pPayload.put("projectId", projectId);
                pPayload.put("sceneId", targetScene.get("id"));
                pPayload.put("code", targetScene.get("codeContent"));
                pPayload.put("aspectRatio", aspectRatio);
                pPayload.put("durationSec", targetScene.getOrDefault("durationSec", 14.0));
                pPayload.put("beats", targetScene.getOrDefault("beats", List.of()));
                pPayload.put("sampleTimes", targetScene.getOrDefault("sampleTimes", List.of()));
                pPayload.put("subtitles", targetScene.getOrDefault("subtitles", List.of()));
                pPayload.put("styleMeta", newStyle.getOrDefault("meta", Map.of()));
                pPayload.put("audioMode", project.get("audioMode"));
                Map<String, Object> prevRes = pythonVideoClient.previewSceneOnly(pPayload, currentTraceId());
                if (prevRes != null && Boolean.TRUE.equals(prevRes.get("ok"))) {
                    Map<String, Object> mergedQc = preserveQcMetadata(
                            targetScene,
                            prevRes.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                    );
                    repository.updateScenePreviewOnly(
                            userId,
                            stringVal(targetScene.get("id")),
                            prevRes.get("previewFrames") instanceof List<?> l ? l : List.of(),
                            stringVal(prevRes.get("contactSheetUrl")),
                            stringVal(prevRes.get("blindContactSheetUrl")),
                            stringVal(prevRes.get("previewClipUrl")),
                            mergedQc
                    );
                }
            } catch (Exception ex) {
                log.warn("switchProjectStyle preview re-render failed for project={} scene={}: {}", projectId, targetScene.get("id"), ex.getMessage());
                previewWarning = "新风格已保存，但实时重渲预览失败（可手动点击单段重新预览）。";
            }
        }
        Map<String, Object> detail = new LinkedHashMap<>(planningService.getProjectDetail(userId, projectId));
        if (!previewWarning.isBlank()) {
            detail.put("previewWarning", previewWarning);
        }
        return detail;
    }

    public Map<String, Object> renderProject(long userId, String projectId, Map<String, Object> body) {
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
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        support.emitProgress(jobId, "RUNNING", 5, "正在检查各段缓存并启动原生 Skia 渲染…", Map.of("projectId", projectId));

        try {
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
                    Map<String, Object> subBody = new LinkedHashMap<>();
                    subBody.put("useLlm", useLlm);
                    if (vlmProviderId != null && !vlmProviderId.isBlank() && vlmModel != null && !vlmModel.isBlank()) {
                        subBody.put("vlmProviderId", vlmProviderId);
                        subBody.put("vlmModel", vlmModel);
                    }
                    Map<String, Object> genOut = generateSceneCodeInternal(userId, sceneId, subBody, jobId, false);
                    @SuppressWarnings("unchecked")
                    Map<String, Object> refreshed = (Map<String, Object>) genOut.get("scene");
                    scene = refreshed;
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
                    rPayload.put("styleMeta", style.getOrDefault("meta", Map.of()));
                    rPayload.put("audioMode", project.get("audioMode"));
                    rPayload.put("hideSubtitles", hideSubtitles);
                    Map<String, Object> renderRes = pythonVideoClient.renderScene(rPayload, currentTraceId());
                    clipUrl = stringVal(renderRes.get("renderedClipUrl"));
                    if (!hideSubtitles) {
                        repository.updateSceneRenderedClip(userId, sceneId, clipUrl, fps);
                    }
                }

                Map<String, Object> muxScene = new LinkedHashMap<>(scene);
                muxScene.put("renderedClipUrl", clipUrl);
                muxScenes.add(muxScene);
            }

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

            Map<String, Object> muxRes = pythonVideoClient.muxProject(muxPayload, currentTraceId());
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
        }
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> vlmRefineScene(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String existingCode = stringVal(scene.get("codeContent")).trim();
        if (existingCode.isBlank()) {
            throw ApiException.badRequest("该段落尚未生成画面代码，请先生成预览。");
        }
        Map<String, Object> vlmCfg = support.resolveOptionalVlmPayload(userId, body);
        if (vlmCfg == null) {
            throw ApiException.badRequest("请先在右侧「生成设置」中选择一个多模态视觉模型（VLM），再使用「VLM 看图精修」。");
        }
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        if (!async) {
            return executeVlmRefineScene(userId, sceneId, body, vlmCfg, null);
        }
        String projectId = stringVal(scene.get("projectId"));
        String jobId = "vjob_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        repository.insertJob(jobId, userId, projectId, sceneId, "SCENE_VLM_REFINE", 30);
        support.emitProgress(jobId, "QUEUED", 5, "已启动 VLM 看图精修任务，正在审核 6 帧抽查图…", Map.of("sceneId", sceneId));
        String traceId = currentTraceId();
        Map<String, Object> bodyCopy = body != null ? new LinkedHashMap<>(body) : Map.of();
        support.submitTrackedJob(jobId, userId, () -> {
            MDC.put("traceId", traceId);
            try {
                support.checkJobNotCancelled(jobId);
                Map<String, Object> res = executeVlmRefineScene(userId, sceneId, bodyCopy, vlmCfg, jobId);
                support.checkJobNotCancelled(jobId);
                boolean refined = Boolean.TRUE.equals(res.get("refined"));
                String msg = refined
                        ? "VLM 看图审片并完成定点精修，新预览已就绪"
                        : "VLM 看图审片已通过，当前画面未发现严重造型或构图缺陷";
                repository.updateJobStatus(jobId, "DONE", 100, "", res);
                support.emitProgress(jobId, "DONE", 100, msg, Map.of("sceneId", sceneId, "refined", refined));
            } catch (Exception ex) {
                if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                    support.markJobCancelled(jobId, Map.of("sceneId", sceneId));
                } else {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "VLM 看图精修失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of("sceneId", sceneId));
                    support.emitProgress(jobId, "FAILED", 100, msg, Map.of("sceneId", sceneId));
                }
            } finally {
                MDC.clear();
            }
        });
        return Map.of("ok", true, "async", true, "jobId", jobId, "sceneId", sceneId);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> executeVlmRefineScene(
            long userId,
            String sceneId,
            Map<String, Object> body,
            Map<String, Object> vlmCfg,
            String jobId
    ) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("所属项目不存在。"));
        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
        int sceneOrder = ((Number) scene.get("sceneOrder")).intValue();
        String visualBible = project.get("factBundle") instanceof Map<?, ?> fb ? stringVal(fb.get("visualBible")) : "";
        String existingCode = stringVal(scene.get("codeContent")).trim();

        if (jobId != null && !jobId.isBlank()) {
            support.emitProgress(jobId, "RUNNING", 20, "正在调用视觉模型审阅 6 帧无字幕拼图并定位造型/构图问题…", Map.of("sceneId", sceneId));
        }

        Map<String, Object> sceneBrief = new LinkedHashMap<>();
        sceneBrief.put("id", scene.get("id"));
        sceneBrief.put("sceneOrder", sceneOrder);
        sceneBrief.put("keyword", stringVal(scene.get("keyword")));
        sceneBrief.put("visualIntent", stringVal(scene.get("visualIntent")));
        sceneBrief.put("durationSec", scene.getOrDefault("durationSec", 14.0));
        sceneBrief.put("beats", scene.getOrDefault("beats", List.of()));
        sceneBrief.put("subtitles", scene.getOrDefault("subtitles", List.of()));
        sceneBrief.put("sampleTimes", scene.getOrDefault("sampleTimes", List.of()));
        sceneBrief.put("audioWords", scene.getOrDefault("audioWords", List.of()));

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("sceneId", sceneId);
        payload.put("sceneIndex", Math.max(0, sceneOrder - 1));
        payload.put("totalScenes", Math.max(1, allScenes.size()));
        payload.put("aspectRatio", aspectRatio);
        payload.put("contentTrack", resolveContentTrack(body, project));
        String sceneDrawMode = stringVal(scene.get("drawMode")).trim().toLowerCase();
        String effectiveVisualMode = VALID_VISUAL_MODES.contains(sceneDrawMode) && !"auto".equals(sceneDrawMode)
                ? sceneDrawMode
                : resolveVisualMode(body, project);
        payload.put("visualMode", effectiveVisualMode);
        payload.put("worldPreset", worldPreset);
        payload.put("conceptMetaphors", project.getOrDefault("conceptMetaphors", List.of()));
        payload.put("visualBible", visualBible);
        payload.put("scene", sceneBrief);
        payload.put("styleSlug", style.get("slug"));
        payload.put("styleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));
        payload.put("audioMode", project.get("audioMode"));
        payload.put("existingCode", existingCode);
        payload.put("existingBlindSheetUrl", stringVal(scene.get("blindContactSheetUrl")).isBlank()
                ? stringVal(scene.get("contactSheetUrl"))
                : stringVal(scene.get("blindContactSheetUrl")));
        String userFocus = body != null ? stringVal(body.get("instruction")).trim() : "";
        List<Integer> selectedCueIndices = extractSelectedCueIndices(body, scene);
        payload.put("userFocus", userFocus);
        if (!selectedCueIndices.isEmpty()) {
            payload.put("selectedCueIndices", selectedCueIndices);
        }
        List<String> memPos = collectAppliedMemory(scene, 5);
        if (!memPos.isEmpty()) payload.put("editMemoryPositive", memPos);
        List<String> memNeg = collectNegativeMemory(scene);
        if (!memNeg.isEmpty()) payload.put("editMemoryNegative", memNeg);
        payload.put("vlmConfig", vlmCfg);

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        Map<String, Object> res = support.runWithOptionalLlmGuard(userId, "视频VLM看图精修", useLlm, true, false, buildVideoLockMeta(jobId, projectId, sceneId), jobId, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.vlmRefineScene(payload, traceId);
        });

        boolean refined = Boolean.TRUE.equals(res.get("refined"));
        Map<String, Object> vlmAudit = res.get("vlmAudit") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        if (!refined) {
            Map<String, Object> currentSigned = support.signSceneUrls(scene);
            return Map.of("ok", true, "refined", false, "scene", currentSigned, "vlmAudit", vlmAudit);
        }

        String rawStatus = stringVal(res.get("status")).trim().toUpperCase();
        String status = rawStatus.isBlank() ? "CODE_READY" : (VALID_SCENE_STATUSES.contains(rawStatus) ? rawStatus : "QC_WARN");
        List<Map<String, Object>> nextHistory = new ArrayList<>();
        Map<String, Object> snap = new LinkedHashMap<>();
        snap.put("codeVersion", scene.get("codeVersion"));
        snap.put("codeContent", existingCode);
        snap.put("sfxEvents", scene.getOrDefault("sfxEvents", List.of()));
        snap.put("qcReport", scene.getOrDefault("qcReport", Map.of()));
        snap.put("previewFrames", scene.getOrDefault("previewFrames", List.of()));
        snap.put("contactSheetUrl", stringVal(scene.get("contactSheetUrl")));
        snap.put("blindContactSheetUrl", stringVal(scene.get("blindContactSheetUrl")));
        snap.put("previewClipUrl", stringVal(scene.get("previewClipUrl")));
        snap.put("status", stringVal(scene.get("status")));
        String prevApplied = extractAppliedInstruction(scene);
        snap.put("instruction", prevApplied.isBlank() ? "初版生成" : prevApplied);
        snap.put("savedAt", Instant.now().toString());
        nextHistory.add(snap);
        if (scene.get("codeHistory") instanceof List<?> oldList) {
            for (Object item : oldList) {
                if (nextHistory.size() >= 8) break;
                if (item instanceof Map<?, ?> m) nextHistory.add((Map<String, Object>) m);
            }
        }

        Map<String, Object> savedQc = new LinkedHashMap<>(
                res.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
        );
        String appliedIns = stringVal(res.get("appliedInstruction")).trim();
        savedQc.put("appliedInstruction", truncateText(appliedIns.isBlank() ? "VLM 看图精修" : ("VLM精修: " + appliedIns), 240));
        // ManimAgent dual-channel memory hygiene: separate user's explicit focus (M+) from auto VLM audit prose
        savedQc.put("isAutoVlmRefine", true);
        if (!userFocus.isBlank()) {
            savedQc.put("userIntent", truncateText(userFocus, 180));
        }
        String previewWarning = stringVal(res.get("previewWarning")).trim();
        if (!previewWarning.isBlank()) savedQc.put("previewWarning", previewWarning);
        List<String> carryNeg = extractRejectedMemory(scene);
        if (!carryNeg.isEmpty()) savedQc.put("rejectedMemory", carryNeg);

        repository.updateSceneCodeAndPreview(
                userId,
                sceneId,
                stringVal(res.get("code")),
                res.get("sfxEvents") instanceof List<?> l ? l : List.of(),
                savedQc,
                res.get("previewFrames") instanceof List<?> l ? l : List.of(),
                stringVal(res.get("contactSheetUrl")),
                stringVal(res.get("blindContactSheetUrl")),
                stringVal(res.get("previewClipUrl")),
                status,
                nextHistory
        );
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        tryAutoStitchFullPreview(userId, projectId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("refined", true);
        out.put("scene", updatedScene);
        out.put("vlmAudit", vlmAudit);
        if (!previewWarning.isBlank()) out.put("previewWarning", previewWarning);
        return out;
    }

    private static List<Integer> extractSelectedCueIndices(Map<String, Object> body, Map<String, Object> scene) {
        if (body == null) return List.of();
        Object raw = body.get("selectedCueIndices");
        if (!(raw instanceof List<?> list) || list.isEmpty()) {
            return List.of();
        }
        int maxCues = (scene != null && scene.get("subtitles") instanceof List<?> subs) ? subs.size() : 0;
        Set<Integer> seen = new LinkedHashSet<>();
        for (Object item : list) {
            if (item instanceof Boolean) continue;
            int idx;
            if (item instanceof Number n) {
                idx = n.intValue();
            } else {
                try {
                    idx = Integer.parseInt(String.valueOf(item).trim());
                } catch (NumberFormatException ex) {
                    continue;
                }
            }
            if (idx < 0) continue;
            if (maxCues > 0 && idx >= maxCues) continue;
            seen.add(idx);
            if (seen.size() >= 12) break;
        }
        List<Integer> sorted = new ArrayList<>(seen);
        Collections.sort(sorted);
        return sorted;
    }

    private static List<String> extractRejectedMemory(Map<String, Object> scene) {
        List<String> out = new ArrayList<>();
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> qc && qc.get("rejectedMemory") instanceof List<?> list) {
            for (Object item : list) {
                String s = stringVal(item).trim();
                if (!s.isBlank() && !out.contains(s)) {
                    out.add(s);
                }
                if (out.size() >= 3) break;
            }
        }
        return out;
    }

    private static String extractPositiveMemoryIntent(Map<?, ?> qc, String fallbackInstruction) {
        if (qc != null) {
            String explicitIntent = stringVal(qc.get("userIntent")).trim();
            if (!explicitIntent.isBlank()) {
                return explicitIntent;
            }
            if (Boolean.TRUE.equals(qc.get("isAutoVlmRefine"))) {
                return "";
            }
        }
        String raw = stringVal(fallbackInstruction).trim();
        if (raw.isBlank() || "初版生成".equals(raw)) {
            return "";
        }
        // Legacy VLM refine entries already persisted in DB: keep ONLY the user's explicit focus line,
        // never re-inject stale machine audit diagnostics into M+!
        if (raw.startsWith("VLM精修:") || raw.startsWith("VLM 看图精修") || raw.contains("【VLM 视觉导演看图精修指令")) {
            int focusIdx = raw.indexOf("用户重点关注：");
            if (focusIdx >= 0) {
                String tail = raw.substring(focusIdx + "用户重点关注：".length()).trim();
                int endIdx = tail.indexOf('\n');
                if (endIdx >= 0) {
                    tail = tail.substring(0, endIdx).trim();
                }
                int vlmConcIdx = tail.indexOf("视觉审片结论：");
                if (vlmConcIdx >= 0) {
                    tail = tail.substring(0, vlmConcIdx).trim();
                }
                return tail;
            }
            return "";
        }
        return raw;
    }

    private static List<String> collectAppliedMemory(Map<String, Object> scene, int maxItems) {
        List<String> chron = new ArrayList<>();
        if (scene == null) return chron;
        Object rawHist = scene.get("codeHistory");
        if (rawHist instanceof List<?> hist) {
            for (int i = hist.size() - 1; i >= 0; i--) {
                if (hist.get(i) instanceof Map<?, ?> m) {
                    Map<?, ?> snapQc = m.get("qcReport") instanceof Map<?, ?> q ? q : null;
                    String ins = extractPositiveMemoryIntent(snapQc, stringVal(m.get("instruction")));
                    Object ver = m.get("codeVersion");
                    if (!ins.isBlank()) {
                        String label = (ver != null ? ("v" + ver + ": ") : "") + truncateText(ins, 180);
                        if (!chron.contains(label)) chron.add(label);
                    }
                }
            }
        }
        Map<?, ?> curQc = scene.get("qcReport") instanceof Map<?, ?> q ? q : null;
        String cur = extractPositiveMemoryIntent(curQc, extractAppliedInstruction(scene));
        if (!cur.isBlank()) {
            Object ver = scene.get("codeVersion");
            String label = (ver != null ? ("v" + ver + ": ") : "") + truncateText(cur, 180);
            if (!chron.contains(label)) chron.add(label);
        }
        if (chron.size() > maxItems) {
            return new ArrayList<>(chron.subList(chron.size() - maxItems, chron.size()));
        }
        return chron;
    }

    private static List<String> collectNegativeMemory(Map<String, Object> scene) {
        List<String> neg = new ArrayList<>(extractRejectedMemory(scene));
        if (scene != null && scene.get("qcReport") instanceof Map<?, ?> qc && qc.get("level1") instanceof Map<?, ?> l1) {
            if (l1.get("issues") instanceof List<?> issues) {
                for (Object it : issues) {
                    if (it instanceof Map<?, ?> m) {
                        String code = stringVal(m.get("code"));
                        if ("SLOW_FRAME_PERF".equals(code)) {
                            String note = "性能避坑: 上版曾触发单帧过慢，请减少海量 SVG 滤镜/阴影与每帧 DOM 重建，改用轻量矢量节点与 CSS transform 动画";
                            if (!neg.contains(note)) neg.add(note);
                        } else if ("SUBTITLE_BAND_POLLUTION".equals(code)) {
                            String note = "构图避坑: 上版曾触发主体严重沉底侵入底部字幕带，请将核心主体上移至 y=40..840 舞台区，并避免镜头 zoom 与局部 scale 叠加过大";
                            if (!neg.contains(note)) neg.add(note);
                        }
                    }
                }
            }
        }
        return neg.size() > 3 ? new ArrayList<>(neg.subList(0, 3)) : neg;
    }
}
