package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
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
 * Orchestrates multimodal VLM visual inspection and targeted scene code refinement (sync & async).
 */
final class VideoVlmRefineService {

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPreviewAndStyleService previewService;

    VideoVlmRefineService(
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
    Map<String, Object> vlmRefineScene(long userId, String sceneId, Map<String, Object> body) {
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
        repository.updateJobStatus(jobId, "RUNNING", 5, "", Map.of("sceneId", sceneId));
        support.emitProgress(jobId, "QUEUED", 5, "已启动 VLM 看图精修任务，正在准备 6 帧抽查图…", Map.of("sceneId", sceneId));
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
        String visualBible = VideoCinemaOptions.composeEffectiveVisualBible(project, sceneOrder);
        String existingCode = stringVal(scene.get("codeContent")).trim();

        if (jobId != null && !jobId.isBlank()) {
            repository.updateJobStatus(jobId, "RUNNING", 15, "", Map.of("sceneId", sceneId));
            support.emitProgress(jobId, "RUNNING", 15, "正在调用视觉模型审阅 6 帧无字幕拼图并定位造型/构图问题…", Map.of("sceneId", sceneId));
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
        payload.put("prevSceneSummary", VideoSceneCodeService.buildPreviousSceneSummary(allScenes, sceneOrder));
        payload.put("scene", sceneBrief);
        payload.put("styleSlug", style.get("slug"));
        payload.put("styleMarkdown", style.get("compiledStyleMarkdown"));
        payload.put("styleMeta", VideoCinemaOptions.enrichStyleMeta(style, project));
        payload.put("audioMode", project.get("audioMode"));
        String sharedVisualCode = VideoCinemaOptions.extractSharedVisualCode(project);
        if (!sharedVisualCode.isBlank()) {
            payload.put("sharedVisualCode", sharedVisualCode);
        }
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
        if (jobId != null && !jobId.isBlank()) {
            payload.put("progressJobId", jobId);
        }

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
        List<Map<String, Object>> nextHistory = prependHistorySnapshot(scene, existingCode);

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
        if (jobId != null && !jobId.isBlank()) {
            repository.updateJobStatus(jobId, "RUNNING", 92, "", Map.of("sceneId", sceneId));
            support.emitProgress(jobId, "RUNNING", 92, "VLM 精修完成，正在保存并同步整片预览…", Map.of("sceneId", sceneId));
        }
        Map<String, Object> updatedScene = support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow());
        previewService.tryAutoStitchFullPreview(userId, projectId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("refined", true);
        out.put("scene", updatedScene);
        out.put("vlmAudit", vlmAudit);
        if (!previewWarning.isBlank()) out.put("previewWarning", previewWarning);
        return out;
    }
}
