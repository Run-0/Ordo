package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import com.ordo.gateway.PythonWorkflowException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_AUDIO_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.inferWorldPresetFromStyle;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoSceneHistoryMemory.isPreviewStyleStale;
import static com.ordo.modules.video.VideoSceneHistoryMemory.preserveQcMetadata;

/**
 * 0-Token scene preview rendering, lossless full-film preview stitching, and instant style switching.
 */
final class VideoPreviewAndStyleService {

    private static final Logger log = LoggerFactory.getLogger(VideoPreviewAndStyleService.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoPlanningService planningService;

    VideoPreviewAndStyleService(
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
    Map<String, Object> switchProjectStyle(long userId, String projectId, Map<String, Object> body) {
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
                Map<String, Object> pPayload = buildPreviewPayload(userId, projectId, project, targetScene, aspectRatio, newStyle, null);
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

    /**
     * Updates project audio settings (audioMode / bgm) and default export targetFps without touching scene code.
     * Re-muxes the lossless full preview (~1s, 0-token) when audio changed and all scenes already have previews.
     */
    Map<String, Object> updateProjectSettings(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        Map<String, Object> req = body != null ? body : Map.of();

        String currentAudio = stringVal(project.get("audioMode")).isBlank() ? "cinema_sfx" : stringVal(project.get("audioMode"));
        String audioMode = req.containsKey("audioMode") && !stringVal(req.get("audioMode")).isBlank()
                ? stringVal(req.get("audioMode")).trim()
                : currentAudio;
        if (!VALID_AUDIO_MODES.contains(audioMode)) {
            throw ApiException.badRequest("audioMode 必须为 cinema_sfx、beat_sync、narrated 或 silent。");
        }

        int currentFps = project.get("targetFps") instanceof Number n ? n.intValue() : 60;
        int targetFps = req.get("targetFps") instanceof Number n ? n.intValue() : currentFps;
        if (!PHASE12_ALLOWED_FPS.contains(targetFps)) {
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
        String bgmId = (rawBgmId.isEmpty() || "none".equalsIgnoreCase(rawBgmId)) ? "" : rawBgmId;
        if ("silent".equals(audioMode) || "cinema_sfx".equals(audioMode)) {
            bgmId = "";
        } else if ("beat_sync".equals(audioMode) && bgmId.isEmpty()) {
            bgmId = "pulse-minimal-120";
        }
        int bgmBpm = req.get("bgmBpm") instanceof Number n
                ? Math.max(60, Math.min(200, n.intValue()))
                : (project.get("bgmBpm") instanceof Number n ? n.intValue() : 120);
        int bgmOffset = req.get("bgmBeatOffsetMs") instanceof Number n
                ? Math.max(0, n.intValue())
                : (project.get("bgmBeatOffsetMs") instanceof Number n ? n.intValue() : 0);
        if (!bgmId.isEmpty()) {
            var userBgm = repository.findUserBgm(userId, bgmId);
            if (userBgm.isPresent()) {
                bgmBpm = ((Number) userBgm.get().get("bpm")).intValue();
                bgmOffset = ((Number) userBgm.get().get("beatOffsetMs")).intValue();
            }
        }

        String currentSubtitleStyle = VideoCinemaOptions.resolveSubtitleStyle(null, project);
        String nextSubtitleStyle = req.containsKey("subtitleStyle")
                ? VideoCinemaOptions.resolveSubtitleStyle(req, project)
                : currentSubtitleStyle;
        if (req.containsKey("subtitleStyle") && !VideoCinemaOptions.VALID_SUBTITLE_STYLES.contains(stringVal(req.get("subtitleStyle")).trim().toLowerCase())) {
            throw ApiException.badRequest("subtitleStyle 仅支持 cinematic_serif、clean_sans、pill 或 none。");
        }
        boolean subtitleStyleChanged = !nextSubtitleStyle.equals(currentSubtitleStyle);

        boolean audioChanged = !audioMode.equals(currentAudio) || !bgmId.equals(currentBgmId) || voiceChanged;
        repository.updateProjectSettings(userId, projectId, audioMode, bgmId, bgmBpm, bgmOffset, targetFps, audioChanged || subtitleStyleChanged);
        if (voiceChanged) {
            repository.updateProjectVoice(userId, projectId, nextVoiceId);
        }

        boolean needNarrationResync = "narrated".equals(audioMode)
                && (voiceChanged || !"narrated".equals(currentAudio));
        if (needNarrationResync) {
            resyncNarratedScenesTiming(userId, projectId, nextVoiceId, bgmBpm, bgmOffset);
        }

        if (subtitleStyleChanged) {
            @SuppressWarnings("unchecked")
            Map<String, Object> nextFactBundle = new LinkedHashMap<>(
                    project.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
            );
            nextFactBundle.put("subtitleStyle", nextSubtitleStyle);
            String projStatus = stringVal(project.get("status")).isBlank() ? "DRAFT" : stringVal(project.get("status"));
            if ("RENDERED".equals(projStatus)) projStatus = "STORYBOARD_READY";
            repository.updateProjectFactsAndStatus(userId, projectId, nextFactBundle, projStatus);
            List<Map<String, Object>> allScenes = repository.listScenes(userId, projectId);
            for (Map<String, Object> sc : allScenes) {
                if (stringVal(sc.get("codeContent")).isBlank()) continue;
                @SuppressWarnings("unchecked")
                Map<String, Object> staleQc = new LinkedHashMap<>(
                        sc.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                );
                staleQc.put("previewStyleStale", true);
                String scStatus = stringVal(sc.get("status")).isBlank() ? "CODE_READY" : stringVal(sc.get("status"));
                repository.updateSceneQcStatus(userId, stringVal(sc.get("id")), scStatus, staleQc);
            }
        }

        if (audioChanged || subtitleStyleChanged) {
            tryAutoStitchFullPreview(userId, projectId);
        }
        return planningService.getProjectDetail(userId, projectId);
    }

    @SuppressWarnings("unchecked")
    private void resyncNarratedScenesTiming(long userId, String projectId, String voiceId, int bgmBpm, int bgmOffset) {
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        for (Map<String, Object> sc : scenes) {
            String scId = stringVal(sc.get("id"));
            if (scId.isBlank()) continue;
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
                Map<String, Object> refreshed = pythonVideoClient.refreshSceneTiming(tPayload, currentTraceId());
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
                    if (!stringVal(sc.get("codeContent")).isBlank()) {
                        Map<String, Object> staleQc = new LinkedHashMap<>(
                                sc.get("qcReport") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of()
                        );
                        staleQc.put("previewStyleStale", true);
                        String st = stringVal(sc.get("status")).isBlank() ? "CODE_READY" : stringVal(sc.get("status"));
                        repository.updateSceneQcStatus(userId, scId, st, staleQc);
                    }
                }
            } catch (Exception ex) {
                log.warn("resyncNarratedScenesTiming failed for project={} scene={}: {}", projectId, scId, ex.getMessage());
            }
        }
    }
}
