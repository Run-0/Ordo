package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoSceneHistoryMemory.isPreviewStyleStale;
import static com.ordo.modules.video.VideoSceneHistoryMemory.preserveQcMetadata;

/**
 * 0-Token scene preview rendering and lossless full-film preview stitching.
 */
final class VideoPreviewAndStyleService {

    private static final Logger log = LoggerFactory.getLogger(VideoPreviewAndStyleService.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;

    VideoPreviewAndStyleService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoPlanningService planningService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
    }

    static Map<String, Object> buildPreviewPayload(
            long userId,
            String projectId,
            Map<String, Object> project,
            Map<String, Object> scene,
            String aspectRatio,
            Map<String, Object> style,
            Integer previewFps
    ) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("sceneId", scene.get("id"));
        payload.put("code", scene.get("codeContent"));
        payload.put("aspectRatio", aspectRatio);
        payload.put("durationSec", scene.getOrDefault("durationSec", 14.0));
        payload.put("beats", scene.getOrDefault("beats", List.of()));
        payload.put("sampleTimes", scene.getOrDefault("sampleTimes", List.of()));
        payload.put("subtitles", scene.getOrDefault("subtitles", List.of()));
        payload.put("styleMeta", VideoCinemaOptions.enrichStyleMeta(style, project));
        payload.put("audioMode", project.get("audioMode"));
        String sharedVisualCode = VideoCinemaOptions.extractSharedVisualCode(project);
        if (!sharedVisualCode.isBlank()) {
            payload.put("sharedVisualCode", sharedVisualCode);
        }
        if (previewFps != null) {
            payload.put("previewFps", previewFps);
        }
        return payload;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> previewSceneOnly(long userId, String sceneId, Map<String, Object> body) {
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

        Map<String, Object> pPayload = buildPreviewPayload(userId, projectId, project, scene, aspectRatio, style, previewFps);
        pPayload.put("code", code);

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
        String previewVideoUrl = tryAutoStitchFullPreview(userId, projectId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("scene", updatedScene);
        out.put("previewFps", previewFps);
        if (!previewVideoUrl.isBlank()) out.put("previewVideoUrl", previewVideoUrl);
        return out;
    }

    /**
     * Fast (~1s) lossless `-c:v copy` concat of all scenes' 30fps preview clips + audio for full-film preview.
     */
    @SuppressWarnings("unchecked")
    Map<String, Object> buildFullPreview(long userId, String projectId) {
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
                Map<String, Object> pPayload = buildPreviewPayload(userId, projectId, project, s, aspectRatio, activeStyle, 30);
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

    String tryAutoStitchFullPreview(long userId, String projectId) {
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
        } catch (Exception ex) {
            log.debug("tryAutoStitchFullPreview skipped project={}: {}", projectId, ex.getMessage());
            return "";
        }
    }
}
