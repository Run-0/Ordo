package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_ASPECT_RATIOS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_AUDIO_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_KNOWLEDGE_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_VISUAL_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_WORLD_PRESETS;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.inferWorldPresetFromStyle;
import static com.ordo.modules.video.VideoExecutionSupport.resolveContentTrack;
import static com.ordo.modules.video.VideoExecutionSupport.resolveTargetDurationSec;
import static com.ordo.modules.video.VideoExecutionSupport.resolveVisualMode;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;

/**
 * Handles video project CRUD, sample approval, and scene script/timing editing,
 * while delegating concept/storyboard orchestration to {@link VideoConceptAndStoryboardService}.
 */
@Service
public class VideoPlanningService {

    private static final Logger log = LoggerFactory.getLogger(VideoPlanningService.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;
    private final VideoConceptAndStoryboardService conceptAndStoryboardService;

    @Autowired
    public VideoPlanningService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support,
            VideoConceptAndStoryboardService conceptAndStoryboardService
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
        this.conceptAndStoryboardService = conceptAndStoryboardService;
    }

    /**
     * Standalone constructor for unit tests wiring mocks directly without a Spring context.
     */
    public VideoPlanningService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support
    ) {
        this(repository, pythonVideoClient, support, new VideoConceptAndStoryboardService(repository, pythonVideoClient, support));
    }

    public Map<String, Object> listProjects(long userId) {
        return Map.of(
                "projects", repository.listProjects(userId),
                "knowledgeSourceCount", repository.countKnowledgeSources(userId)
        );
    }

    public Map<String, Object> getProjectDetail(long userId, String projectId) {
        Map<String, Object> project = support.signProjectUrls(repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。")));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId).stream()
                .map(support::signSceneUrls)
                .toList();
        return Map.of("ok", true, "project", project, "scenes", scenes);
    }

    public Map<String, Object> createProject(long userId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");

        // Mandatory explicit knowledgeMode selection (NONE | KB)
        String knowledgeMode = stringVal(body.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(knowledgeMode)) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    "创建视频前必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
                    "KNOWLEDGE_MODE_REQUIRED"
            );
        }

        // Front-gate empty KB interception
        if ("KB".equals(knowledgeMode) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(
                    HttpStatus.UNPROCESSABLE_ENTITY,
                    "当前工作区知识库资料为 0，请先上传知识库资料或改选「独立创作」模式。",
                    "EMPTY_KNOWLEDGE_BASE"
            );
        }

        String topic = stringVal(body.get("topic")).trim();
        if (topic.isEmpty() || topic.length() > 240) {
            throw ApiException.badRequest("视频选题不能为空，且不超过 240 字。");
        }

        String audioMode = stringVal(body.get("audioMode")).isBlank() ? "cinema_sfx" : stringVal(body.get("audioMode")).trim();
        if (!VALID_AUDIO_MODES.contains(audioMode)) {
            throw ApiException.badRequest("audioMode 必须为 cinema_sfx、beat_sync、narrated 或 silent。");
        }

        int targetFps = body.get("targetFps") instanceof Number n ? n.intValue() : 60;
        if (!PHASE12_ALLOWED_FPS.contains(targetFps)) {
            throw ApiException.badRequest("当前阶段仅支持 30fps（预览）或 60fps（发布成片），120fps 将在后续开放。");
        }

        String aspectRatio = stringVal(body.get("aspectRatio")).isBlank() ? "16:9" : stringVal(body.get("aspectRatio")).trim();
        if (!VALID_ASPECT_RATIOS.contains(aspectRatio)) {
            throw ApiException.badRequest("aspectRatio 仅支持 16:9 横屏或 9:16 竖屏画幅。");
        }

        String rawWorldPreset = stringVal(body.get("worldPreset")).trim().toLowerCase();
        boolean autoWorldPreset = !VALID_WORLD_PRESETS.contains(rawWorldPreset);
        String worldPreset = autoWorldPreset ? "nocturne" : rawWorldPreset;

        String rawStyleId = stringVal(body.get("styleId")).trim();
        String styleId = (rawStyleId.isEmpty() || "none".equalsIgnoreCase(rawStyleId)) ? null : rawStyleId;
        if (styleId != null) {
            Map<String, Object> chosenStyle = repository.findStyleAccessible(userId, styleId)
                    .orElseThrow(() -> ApiException.badRequest("所选视频风格不存在或无权使用。"));
            worldPreset = inferWorldPresetFromStyle(chosenStyle, worldPreset);
            autoWorldPreset = false;
        }

        String rawBgmId = stringVal(body.get("bgmId")).trim();
        String bgmId = (rawBgmId.isEmpty() || "none".equalsIgnoreCase(rawBgmId)) ? "" : rawBgmId;
        if ("silent".equals(audioMode) || "cinema_sfx".equals(audioMode)) {
            bgmId = "";
        } else if ("beat_sync".equals(audioMode) && bgmId.isEmpty()) {
            bgmId = "pulse-minimal-120";
        }
        int bgmBpm = body.get("bgmBpm") instanceof Number n ? Math.max(60, Math.min(200, n.intValue())) : 120;
        int bgmOffset = body.get("bgmBeatOffsetMs") instanceof Number n ? Math.max(0, n.intValue()) : 0;
        if (!bgmId.isEmpty()) {
            var userBgm = repository.findUserBgm(userId, bgmId);
            if (userBgm.isPresent()) {
                bgmBpm = ((Number) userBgm.get().get("bpm")).intValue();
                bgmOffset = ((Number) userBgm.get().get("beatOffsetMs")).intValue();
            }
        }

        String projectId = "vproj_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        Map<String, Object> record = new LinkedHashMap<>();
        record.put("id", projectId);
        record.put("userId", userId);
        record.put("itemId", body.get("itemId") instanceof String s && !s.isBlank() ? s.trim() : null);
        record.put("title", stringVal(body.get("title")).isBlank() ? topic.substring(0, Math.min(48, topic.length())) : stringVal(body.get("title")).trim());
        record.put("topic", topic);
        record.put("referenceText", stringVal(body.get("referenceText")).trim());
        record.put("knowledgeMode", knowledgeMode);
        record.put("styleId", styleId);
        record.put("audioMode", audioMode);
        record.put("burnSubtitles", body.get("burnSubtitles") == null || Boolean.TRUE.equals(body.get("burnSubtitles")));
        record.put("targetFps", targetFps);
        record.put("aspectRatio", aspectRatio);
        record.put("worldPreset", worldPreset);
        record.put("ttsProvider", "edge-tts");
        record.put("voiceId", VideoCinemaOptions.normalizeVoiceId(body.get("voiceId")));
        String contentTrack = resolveContentTrack(body, null);
        String visualMode = resolveVisualMode(body, null);
        int targetDurationSec = resolveTargetDurationSec(body, null);
        String directionHint = truncateText(stringVal(body.get("directionHint")).trim(), 300);
        Map<String, Object> initialFactBundle = new LinkedHashMap<>();
        initialFactBundle.put("contentTrack", contentTrack);
        initialFactBundle.put("visualMode", visualMode);
        initialFactBundle.put("targetDurationSec", targetDurationSec);
        initialFactBundle.put("subtitleStyle", VideoCinemaOptions.resolveSubtitleStyle(body, null));
        if (autoWorldPreset) initialFactBundle.put("autoWorldPreset", true);
        if (!directionHint.isBlank()) {
            initialFactBundle.put("directionHint", directionHint);
        }
        record.put("bgmId", bgmId);
        record.put("bgmBpm", bgmBpm);
        record.put("bgmBeatOffsetMs", bgmOffset);
        record.put("factBundle", initialFactBundle);

        repository.insertProject(record);
        return Map.of("ok", true, "project", repository.findProject(userId, projectId).orElseThrow());
    }

    public Map<String, Object> deleteProject(long userId, String projectId) {
        if (repository.deleteProject(userId, projectId) == 0) throw ApiException.notFound("视频项目不存在。");
        VideoMediaFileHelper.deleteProjectMediaQuietly(support.resolveMediaRoot(), userId, projectId);
        return Map.of("ok", true, "deletedId", projectId);
    }

    public Map<String, Object> generateConcepts(long userId, String projectId, Map<String, Object> body) {
        return conceptAndStoryboardService.generateConcepts(userId, projectId, body);
    }

    public Map<String, Object> updateConcepts(long userId, String projectId, Map<String, Object> body) {
        return conceptAndStoryboardService.updateConcepts(userId, projectId, body);
    }

    public Map<String, Object> generateStoryboard(long userId, String projectId, Map<String, Object> body) {
        return conceptAndStoryboardService.generateStoryboard(userId, projectId, body);
    }

    public Map<String, Object> approveSample(long userId, String projectId) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        List<Map<String, Object>> scenes = repository.listScenes(userId, projectId);
        if (scenes.isEmpty()) throw ApiException.badRequest("请先生成分镜与第 1 段样片，再确认放行。");
        Map<String, Object> first = scenes.get(0);
        if (stringVal(first.get("previewClipUrl")).isBlank()) throw ApiException.badRequest("第 1 段样片尚未生成，请先点击「生成首段样片」。");
        String pilotAnchor = VideoCinemaOptions.persistPilotStyleAnchorIfPresent(repository, userId, projectId, project, first);
        repository.updateProjectSampleApproved(userId, projectId, true);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("sampleApproved", true);
        if (!pilotAnchor.isBlank()) out.put("pilotStyleAnchor", pilotAnchor);
        out.put("project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
        return out;
    }

    public Map<String, Object> updateScene(long userId, String sceneId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> existing = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String rawBadge = body.containsKey("badge") ? stringVal(body.get("badge")).trim() : stringVal(existing.get("badge"));
        String rawKeyword = body.containsKey("keyword") ? stringVal(body.get("keyword")).trim() : stringVal(existing.get("keyword"));
        String badge = rawBadge.length() > 32 ? rawBadge.substring(0, 32) : rawBadge;
        String keyword = rawKeyword.length() > 64 ? rawKeyword.substring(0, 64) : rawKeyword;
        String narration = body.containsKey("narration") ? stringVal(body.get("narration")).trim() : stringVal(existing.get("narration"));
        String visualIntent = body.containsKey("visualIntent") ? stringVal(body.get("visualIntent")).trim() : stringVal(existing.get("visualIntent"));
        String existingDrawMode = stringVal(existing.get("drawMode")).trim().toLowerCase();
        String drawMode = existingDrawMode.isBlank() ? "simulation_stage" : existingDrawMode;
        Object rawDrawMode = body.containsKey("drawMode") ? body.get("drawMode") : body.get("visualMode");
        if (rawDrawMode != null) {
            String candidateDrawMode = stringVal(rawDrawMode).trim().toLowerCase();
            if (VALID_VISUAL_MODES.contains(candidateDrawMode) && !"auto".equals(candidateDrawMode)) {
                drawMode = candidateDrawMode;
            }
        }
        int oldBeats = existing.get("beatCount") instanceof Number n ? n.intValue() : 8;
        int beatCount = body.get("beatCount") instanceof Number n ? Math.max(4, Math.min(64, n.intValue())) : oldBeats;
        List<?> oldSubtitles = existing.get("subtitles") instanceof List<?> l ? l : List.of();
        List<?> subtitles = body.containsKey("subtitles") && body.get("subtitles") instanceof List<?> l ? l : oldSubtitles;
        List<?> sampleTimes = body.containsKey("sampleTimes") && body.get("sampleTimes") instanceof List<?> l
                ? l
                : (existing.get("sampleTimes") instanceof List<?> old ? old : List.of());

        boolean subtitlesChanged = body.containsKey("subtitles");
        boolean narrationChanged = !narration.equals(stringVal(existing.get("narration")));
        boolean beatsChanged = beatCount != oldBeats;
        repository.updateSceneEditableFields(userId, sceneId, badge, keyword, narration, visualIntent, drawMode, beatCount, subtitles, sampleTimes);

        final String[] timingWarning = {""};
        String projectId = stringVal(existing.get("projectId"));
        if ((narrationChanged || beatsChanged || subtitlesChanged) && !projectId.isBlank()) {
            repository.findProject(userId, projectId).ifPresent(project -> {
                String audioMode = stringVal(project.get("audioMode"));
                boolean isNarrated = "narrated".equals(audioMode);
                boolean needRefresh = ("beat_sync".equals(audioMode) && (beatsChanged || subtitlesChanged))
                        || (isNarrated && (narrationChanged || subtitlesChanged))
                        || subtitlesChanged;
                if (!needRefresh) return;
                try {
                    Map<String, Object> tPayload = new LinkedHashMap<>();
                    tPayload.put("userId", userId);
                    tPayload.put("projectId", projectId);
                    tPayload.put("sceneId", sceneId);
                    tPayload.put("audioMode", audioMode);
                    tPayload.put("narration", narration);
                    tPayload.put("beatCount", beatCount);
                    tPayload.put("bgmBpm", project.getOrDefault("bgmBpm", 120));
                    tPayload.put("bgmBeatOffsetMs", project.getOrDefault("bgmBeatOffsetMs", 0));
                    tPayload.put("voiceId", VideoCinemaOptions.normalizeVoiceId(project.get("voiceId")));
                    tPayload.put("synthesizeTts", isNarrated);
                    tPayload.put("subtitles", subtitles);
                    if (existing.get("durationSec") instanceof Number durNum && durNum.doubleValue() > 0) {
                        tPayload.put("durationSec", durNum.doubleValue());
                    }
                    Map<String, Object> refreshed = pythonVideoClient.refreshSceneTiming(tPayload, currentTraceId());
                    if (refreshed != null && Boolean.TRUE.equals(refreshed.get("ok"))) {
                        int durMs = refreshed.get("audioDurationMs") instanceof Number n ? n.intValue() : 14000;
                        int refreshedBeatCount = refreshed.get("beatCount") instanceof Number n
                                ? Math.max(4, Math.min(64, n.intValue())) : beatCount;
                        List<?> beats = refreshed.get("beats") instanceof List<?> l ? l : List.of();
                        List<?> words = refreshed.get("audioWords") instanceof List<?> l ? l : List.of();
                        List<?> newSamples = refreshed.get("sampleTimes") instanceof List<?> l && !l.isEmpty() ? l : sampleTimes;
                        repository.updateSceneTiming(userId, sceneId, refreshedBeatCount, beats, stringVal(refreshed.get("audioUrl")), durMs, words, newSamples);
                        if (isNarrated && refreshed.get("subtitles") instanceof List<?> alignedSubs && !alignedSubs.isEmpty()) {
                            repository.updateSceneSubtitles(userId, sceneId, alignedSubs);
                        }
                        if (!stringVal(refreshed.get("ttsWarning")).isBlank()) timingWarning[0] = stringVal(refreshed.get("ttsWarning"));
                    }
                } catch (Exception ex) {
                    log.warn("refreshSceneTiming failed for scene={} project={}: {}", sceneId, projectId, ex.getMessage());
                    timingWarning[0] = "时轴/关键帧重算暂失败，已保留文案修改（建议稍后重试或重新生成单段预览）。";
                }
            });
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("scene", support.signSceneUrls(repository.findScene(userId, sceneId).orElseThrow()));
        if (!timingWarning[0].isBlank()) {
            out.put("timingWarning", timingWarning[0]);
        }
        return out;
    }
}
