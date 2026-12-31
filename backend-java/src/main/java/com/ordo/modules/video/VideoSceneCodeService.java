package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static com.ordo.modules.video.VideoExecutionSupport.VALID_SCENE_STATUSES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_VISUAL_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.buildVideoLockMeta;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.resolveContentTrack;
import static com.ordo.modules.video.VideoExecutionSupport.resolveVisualMode;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;
import static com.ordo.modules.video.VideoSceneHistoryMemory.collectAppliedMemory;
import static com.ordo.modules.video.VideoSceneHistoryMemory.collectNegativeMemory;
import static com.ordo.modules.video.VideoSceneHistoryMemory.extractRejectedMemory;
import static com.ordo.modules.video.VideoSceneHistoryMemory.extractSelectedCueIndices;
import static com.ordo.modules.video.VideoSceneHistoryMemory.prependHistorySnapshot;

/**
 * Handles single-scene animation code generation and partial instruction refinement (sync & async).
 */
final class VideoSceneCodeService {

    private static final Logger log = LoggerFactory.getLogger(VideoSceneCodeService.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPreviewAndStyleService previewService;

    VideoSceneCodeService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPreviewAndStyleService previewService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.previewService = previewService;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> regenerateSceneCode(long userId, String sceneId, Map<String, Object> body) {
        boolean async = body != null && Boolean.TRUE.equals(body.get("async"));
        if (!async) {
            return generateSceneCodeInternal(userId, sceneId, body, null, false);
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
        repository.updateJobStatus(jobId, "RUNNING", 5, "", Map.of("projectId", projectId, "sceneId", sceneId));
        support.emitProgress(
                jobId,
                "QUEUED",
                5,
                isPartial ? "已创建局部微调任务，正在调用模型修补代码…" : "已创建单段画面生成任务，正在调用模型与渲染预览…",
                Map.of("projectId", projectId, "sceneId", sceneId)
        );
        bodyCopy.put("_reportSubStageProgress", true);
        support.submitTrackedJob(jobId, userId, () -> {
            MDC.put("traceId", traceId);
            try {
                support.checkJobNotCancelled(jobId);
                repository.updateJobStatus(jobId, "RUNNING", 12, "", Map.of("projectId", projectId, "sceneId", sceneId));
                support.emitProgress(
                        jobId,
                        "RUNNING",
                        12,
                        isPartial ? "正在调用模型局部微调代码…" : "正在调用模型编写本段动画代码…",
                        Map.of("projectId", projectId, "sceneId", sceneId)
                );
                Map<String, Object> result = generateSceneCodeInternal(userId, sceneId, bodyCopy, jobId, false);
                support.checkJobNotCancelled(jobId);
                Map<String, Object> updatedScene = result.get("scene") instanceof Map<?, ?> m
                        ? (Map<String, Object>) m
                        : support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
                String previewWarning = stringVal(result.get("previewWarning"));
                repository.updateJobStatus(jobId, "RUNNING", 94, "", Map.of("projectId", projectId, "sceneId", sceneId));
                support.emitProgress(
                        jobId,
                        "RUNNING",
                        94,
                        "单段预览已就绪，正在同步整片预览…",
                        Map.of("projectId", projectId, "sceneId", sceneId)
                );
                previewService.tryAutoStitchFullPreview(userId, projectId);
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

    @SuppressWarnings("unchecked")
    Map<String, Object> generateSceneCodeInternal(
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
        String prevSummary = buildPreviousSceneSummary(allScenes, sceneOrder);
        String visualBible = VideoCinemaOptions.composeEffectiveVisualBible(project, sceneOrder);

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
        payload.put("styleMeta", VideoCinemaOptions.enrichStyleMeta(style, project));
        payload.put("audioMode", project.get("audioMode"));
        String sharedVisualCode = VideoCinemaOptions.extractSharedVisualCode(project);
        if (!sharedVisualCode.isBlank()) {
            payload.put("sharedVisualCode", sharedVisualCode);
        }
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
        }
        List<String> memNeg = collectNegativeMemory(scene);
        if (!memNeg.isEmpty()) {
            payload.put("editMemoryNegative", memNeg);
        }
        if (vlmCfg != null) {
            payload.put("vlmConfig", vlmCfg);
        }
        if (body != null && Boolean.TRUE.equals(body.get("_reportSubStageProgress")) && !jobId.isBlank()) {
            payload.put("progressJobId", jobId);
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
            List<Map<String, Object>> nextHistory = prependHistorySnapshot(scene, existingCode);
            Map<String, Object> savedQc = new LinkedHashMap<>(
                    res.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
            );
            String appliedLabel = !instruction.isBlank()
                    ? (preserveExisting ? instruction : "整段重写: " + instruction)
                    : "初版生成";
            savedQc.put("appliedInstruction", truncateText(appliedLabel, 240));
            boolean isChecklistFix = preserveExisting
                    && ((body != null && Boolean.TRUE.equals(body.get("isChecklistFix")))
                    || VideoSceneHistoryMemory.isChecklistFixInstruction(null, instruction));
            if (isChecklistFix) {
                savedQc.put("isChecklistFix", true);
            }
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
                previewService.tryAutoStitchFullPreview(userId, projectId);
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
                if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                    support.markJobCancelled(jobId, Map.of("sceneId", sceneId));
                } else {
                    repository.updateJobStatus(jobId, "FAILED", 100, ex.getMessage(), Map.of());
                    support.emitProgress(jobId, "FAILED", 100, ex.getMessage(), Map.of("sceneId", sceneId));
                }
            }
            throw ex;
        } catch (RuntimeException ex) {
            if (ownJob) {
                if (support.isJobCancelled(jobId) || support.isCancelledException(ex)) {
                    support.markJobCancelled(jobId, Map.of("sceneId", sceneId));
                } else {
                    String msg = ex.getMessage() != null && !ex.getMessage().isBlank() ? ex.getMessage() : "单段代码生成失败。";
                    repository.updateJobStatus(jobId, "FAILED", 100, msg, Map.of());
                    support.emitProgress(jobId, "FAILED", 100, msg, Map.of("sceneId", sceneId));
                }
            }
            throw ex;
        }
    }

    static String buildPreviousSceneSummary(List<Map<String, Object>> allScenes, int sceneOrder) {
        for (Map<String, Object> other : allScenes) {
            if (((Number) other.get("sceneOrder")).intValue() == sceneOrder - 1) {
                StringBuilder prevSb = new StringBuilder();
                prevSb.append(stringVal(other.get("keyword"))).append("：").append(stringVal(other.get("visualIntent")));
                List<String> prevAppliedList = collectAppliedMemory(other, 2);
                if (!prevAppliedList.isEmpty()) {
                    prevSb.append("｜前段已生效微调：").append(String.join("；", prevAppliedList));
                }
                return prevSb.toString();
            }
        }
        return "";
    }
}
