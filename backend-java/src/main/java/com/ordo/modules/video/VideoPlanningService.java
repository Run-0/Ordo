package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static com.ordo.modules.video.VideoExecutionSupport.MAX_SCENE_COUNT;
import static com.ordo.modules.video.VideoExecutionSupport.PHASE12_ALLOWED_FPS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_ASPECT_RATIOS;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_AUDIO_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_KNOWLEDGE_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_VISUAL_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_WORLD_PRESETS;
import static com.ordo.modules.video.VideoExecutionSupport.appendAvoidMetaphors;
import static com.ordo.modules.video.VideoExecutionSupport.currentTraceId;
import static com.ordo.modules.video.VideoExecutionSupport.extractMapList;
import static com.ordo.modules.video.VideoExecutionSupport.inferWorldPresetFromStyle;
import static com.ordo.modules.video.VideoExecutionSupport.resolveContentTrack;
import static com.ordo.modules.video.VideoExecutionSupport.resolveTargetDurationSec;
import static com.ordo.modules.video.VideoExecutionSupport.resolveVisualMode;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;

/**
 * Handles video project lifecycle, concept metaphor planning, storyboard generation, sample approval,
 * and scene script/timing editing.
 */
@Service
public class VideoPlanningService {

    private static final Logger log = LoggerFactory.getLogger(VideoPlanningService.class);

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;

    public VideoPlanningService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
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

    @SuppressWarnings("unchecked")
    private Map<String, Object> buildCurrentConceptPlan(
            Object rawCurrentPlan,
            Map<String, Object> existingFactBundle,
            List<Map<String, Object>> existingMetaphors
    ) {
        Map<String, Object> rawMap = rawCurrentPlan instanceof Map<?, ?> m
                ? (Map<String, Object>) m
                : Map.of();
        List<Map<String, Object>> sourceCards = extractMapList(rawMap.get("conceptMetaphors"));
        if (sourceCards.isEmpty()) {
            sourceCards = existingMetaphors;
        }
        List<Map<String, Object>> cleanedCards = new ArrayList<>();
        for (Map<String, Object> item : sourceCards) {
            if (cleanedCards.size() >= MAX_SCENE_COUNT) break;
            String concept = truncateText(stringVal(item.get("concept")), 40);
            String everyday = truncateText(stringVal(item.get("everydayMetaphor")), 60);
            if (concept.isBlank() && everyday.isBlank()) continue;
            Map<String, Object> card = new LinkedHashMap<>();
            card.put("concept", concept);
            String vm = stringVal(item.get("visualMode")).trim();
            if (!vm.isBlank()) card.put("visualMode", vm);
            card.put("everydayMetaphor", everyday);
            card.put("visualAnchor", truncateText(stringVal(item.get("visualAnchor")), 100));
            card.put("whyItClicks", truncateText(stringVal(item.get("whyItClicks")), 120));
            card.put("locked", Boolean.TRUE.equals(item.get("locked")));
            cleanedCards.add(card);
        }
        if (cleanedCards.isEmpty()) return Map.of();

        String thesis = truncateText(stringVal(rawMap.get("oneLineThesis")).trim(), 60);
        if (thesis.isBlank()) thesis = truncateText(stringVal(existingFactBundle.get("oneLineThesis")).trim(), 60);
        String aha = truncateText(stringVal(rawMap.get("ahaMoment")).trim(), 140);
        if (aha.isBlank()) aha = truncateText(stringVal(existingFactBundle.get("ahaMoment")).trim(), 140);
        String bible = truncateText(stringVal(rawMap.get("visualBible")).trim(), 300);
        if (bible.isBlank()) bible = truncateText(stringVal(existingFactBundle.get("visualBible")).trim(), 300);

        Map<String, Object> plan = new LinkedHashMap<>();
        if (!thesis.isBlank()) plan.put("oneLineThesis", thesis);
        if (!aha.isBlank()) plan.put("ahaMoment", aha);
        if (!bible.isBlank()) plan.put("visualBible", bible);
        plan.put("conceptMetaphors", cleanedCards);
        return plan;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> generateConcepts(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));

        String km = body != null && body.get("knowledgeMode") != null
                ? stringVal(body.get("knowledgeMode")).trim().toUpperCase()
                : stringVal(project.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(km)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "生成具象概念必须指定有效 knowledgeMode（NONE/KB）。", "KNOWLEDGE_MODE_REQUIRED");
        }
        if ("KB".equals(km) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "当前工作区知识库资料为 0，请先上传资料或改选独立创作。", "EMPTY_KNOWLEDGE_BASE");
        }

        String worldPreset = stringVal(project.get("worldPreset"));
        Map<String, Object> style = support.resolveStyleForProject(userId, stringVal(project.get("styleId")).trim(), worldPreset);
        Map<String, Object> existingFactBundle = project.get("factBundle") instanceof Map<?, ?> fb
                ? new LinkedHashMap<>((Map<String, Object>) fb)
                : new LinkedHashMap<>();
        List<Map<String, Object>> existingMetaphors = extractMapList(project.get("conceptMetaphors"));
        List<Map<String, Object>> existingHistory = extractMapList(existingFactBundle.get("conceptHistory"));

        String reqDirectionHint = body != null ? truncateText(stringVal(body.get("directionHint")).trim(), 300) : "";
        boolean hasExistingPlan = !existingMetaphors.isEmpty();
        boolean refineCurrentPlan = hasExistingPlan && !reqDirectionHint.isBlank();
        String directionHint = !reqDirectionHint.isBlank()
                ? reqDirectionHint
                : truncateText(stringVal(existingFactBundle.get("directionHint")).trim(), 300);
        List<Map<String, Object>> lockedMetaphors = body != null ? extractMapList(body.get("lockedMetaphors")) : List.of();
        Set<String> lockedKeys = new LinkedHashSet<>();
        for (Map<String, Object> lm : lockedMetaphors) {
            String em = stringVal(lm.get("everydayMetaphor")).trim().toLowerCase();
            if (!em.isBlank()) lockedKeys.add(em);
        }

        List<String> avoidMetaphors = new ArrayList<>();
        if (!refineCurrentPlan) {
            appendAvoidMetaphors(avoidMetaphors, existingMetaphors, stringVal(existingFactBundle.get("visualBible")), lockedKeys);
            for (int i = 0; i < existingHistory.size() && i < 3; i++) {
                Map<String, Object> h = existingHistory.get(i);
                appendAvoidMetaphors(avoidMetaphors, extractMapList(h.get("conceptMetaphors")), stringVal(h.get("visualBible")), lockedKeys);
            }
        }
        Map<String, Object> currentPlan = refineCurrentPlan
                ? buildCurrentConceptPlan(body != null ? body.get("currentPlan") : null, existingFactBundle, existingMetaphors)
                : null;
        int currentConceptVer = existingFactBundle.get("conceptVersion") instanceof Number n
                ? n.intValue()
                : (existingMetaphors.isEmpty() ? 0 : 1);
        int regenerateAttempt = existingMetaphors.isEmpty() ? 0 : Math.max(1, existingHistory.size() + 1);

        String contentTrack = resolveContentTrack(body, project);
        String visualMode = resolveVisualMode(body, project);
        int targetDurationSec = resolveTargetDurationSec(body, project);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("topic", project.get("topic"));
        payload.put("knowledgeMode", km);
        payload.put("contentTrack", contentTrack);
        payload.put("visualMode", visualMode);
        payload.put("aspectRatio", stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio")));
        payload.put("targetDurationSec", targetDurationSec);
        payload.put("referenceText", project.getOrDefault("referenceText", ""));
        String styleIdStr = stringVal(project.get("styleId")).trim();
        payload.put("styleName", styleIdStr.isBlank() ? "" : stringVal(style.get("name")));
        String requestedPreset = body != null && body.get("worldPreset") != null ? stringVal(body.get("worldPreset")).trim().toLowerCase() : "";
        boolean isAutoWorldPreset = styleIdStr.isBlank() && Boolean.TRUE.equals(existingFactBundle.get("autoWorldPreset"));
        String effectiveConceptPreset = VALID_WORLD_PRESETS.contains(requestedPreset)
                ? requestedPreset
                : (isAutoWorldPreset ? "" : worldPreset);
        payload.put("worldPreset", effectiveConceptPreset);
        if (!directionHint.isBlank()) {
            payload.put("directionHint", directionHint);
        }
        if (currentPlan != null && !currentPlan.isEmpty()) {
            payload.put("currentPlan", currentPlan);
        }
        if (!avoidMetaphors.isEmpty()) {
            payload.put("avoidMetaphors", avoidMetaphors.size() > 16 ? avoidMetaphors.subList(0, 16) : avoidMetaphors);
        }
        if (!lockedMetaphors.isEmpty()) {
            payload.put("lockedMetaphors", lockedMetaphors);
        }
        if (regenerateAttempt > 0) {
            payload.put("regenerateAttempt", regenerateAttempt);
        }

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        Map<String, Object> res = support.runWithOptionalLlmGuard(userId, "视频具象概念策划", useLlm, false, Map.of("projectId", projectId), null, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.generateConcepts(payload, traceId);
        });

        String resolvedPreset = stringVal(res.get("worldPreset")).isBlank() ? "nocturne" : stringVal(res.get("worldPreset"));
        List<Object> metaphors = res.get("conceptMetaphors") instanceof List<?> l ? new ArrayList<>(l) : List.of();
        Map<String, Object> factBundle = new LinkedHashMap<>(
                res.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        factBundle.put("contentTrack", contentTrack);
        factBundle.put("visualMode", visualMode);
        factBundle.put("targetDurationSec", targetDurationSec);
        factBundle.put("subtitleStyle", VideoCinemaOptions.resolveSubtitleStyle(body, project));
        String initialHint = truncateText(stringVal(existingFactBundle.get("directionHint")).trim(), 300);
        if (!initialHint.isBlank()) factBundle.put("directionHint", initialHint);
        if (!stringVal(res.get("visualBible")).isBlank()) factBundle.put("visualBible", stringVal(res.get("visualBible")));
        if (!stringVal(res.get("oneLineThesis")).isBlank()) factBundle.put("oneLineThesis", stringVal(res.get("oneLineThesis")));
        if (!stringVal(res.get("ahaMoment")).isBlank()) factBundle.put("ahaMoment", stringVal(res.get("ahaMoment")));

        // Archive previous concept version (up to 5) so user can freely switch back and compare
        List<Map<String, Object>> nextConceptHistory = new ArrayList<>();
        if (!existingMetaphors.isEmpty()) {
            Map<String, Object> snap = new LinkedHashMap<>();
            snap.put("version", Math.max(1, currentConceptVer));
            snap.put("worldPreset", worldPreset.isBlank() ? "nocturne" : worldPreset);
            snap.put("oneLineThesis", stringVal(existingFactBundle.get("oneLineThesis")));
            snap.put("ahaMoment", stringVal(existingFactBundle.get("ahaMoment")));
            snap.put("visualBible", stringVal(existingFactBundle.get("visualBible")));
            snap.put("conceptMetaphors", existingMetaphors);
            snap.put("directionHint", stringVal(existingFactBundle.get("lastDirectionHint")));
            snap.put("savedAt", Instant.now().toString());
            nextConceptHistory.add(snap);
        }
        int maxHistVer = Math.max(currentConceptVer, 0);
        for (Map<String, Object> h : existingHistory) {
            if (h.get("version") instanceof Number n) {
                maxHistVer = Math.max(maxHistVer, n.intValue());
            }
            if (nextConceptHistory.size() < 5) {
                nextConceptHistory.add(h);
            }
        }
        factBundle.put("conceptVersion", maxHistVer + 1);
        if (!reqDirectionHint.isBlank()) {
            factBundle.put("lastDirectionHint", reqDirectionHint);
        }
        if (!nextConceptHistory.isEmpty()) {
            factBundle.put("conceptHistory", nextConceptHistory);
        }

        support.bindRecommendedStyleIfAuto(userId, projectId, project, stringVal(res.get("recommendedStyleSlug")).trim());
        repository.updateProjectConcepts(userId, projectId, resolvedPreset, metaphors, factBundle, "CONCEPTS_READY");
        return Map.of(
                "ok", true,
                "worldPreset", resolvedPreset,
                "oneLineThesis", stringVal(res.get("oneLineThesis")),
                "ahaMoment", stringVal(res.get("ahaMoment")),
                "visualBible", stringVal(res.get("visualBible")),
                "conceptMetaphors", metaphors,
                "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow())
        );
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> updateConcepts(long userId, String projectId, Map<String, Object> body) {
        if (body == null) throw ApiException.badRequest("请求体不能为空。");
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));
        Map<String, Object> factBundle = new LinkedHashMap<>(
                project.get("factBundle") instanceof Map<?, ?> fb ? (Map<String, Object>) fb : Map.of()
        );
        if (body.get("restoreHistoryIndex") instanceof Number idxNum) {
            List<Map<String, Object>> history = extractMapList(factBundle.get("conceptHistory"));
            int idx = idxNum.intValue();
            if (idx < 0 || idx >= history.size()) {
                throw ApiException.badRequest("要切换的历史形象方案不存在。");
            }
            Map<String, Object> target = history.get(idx);
            List<Map<String, Object>> nextHist = new ArrayList<>();
            List<Map<String, Object>> curMetaphors = extractMapList(project.get("conceptMetaphors"));
            if (!curMetaphors.isEmpty()) {
                Map<String, Object> curSnap = new LinkedHashMap<>();
                int curVer = factBundle.get("conceptVersion") instanceof Number n ? n.intValue() : (history.size() + 1);
                curSnap.put("version", Math.max(1, curVer));
                curSnap.put("worldPreset", stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset")));
                curSnap.put("oneLineThesis", stringVal(factBundle.get("oneLineThesis")));
                curSnap.put("ahaMoment", stringVal(factBundle.get("ahaMoment")));
                curSnap.put("visualBible", stringVal(factBundle.get("visualBible")));
                curSnap.put("conceptMetaphors", curMetaphors);
                curSnap.put("directionHint", stringVal(factBundle.get("lastDirectionHint")));
                curSnap.put("savedAt", Instant.now().toString());
                nextHist.add(curSnap);
            }
            for (int i = 0; i < history.size(); i++) {
                if (i == idx) continue;
                if (nextHist.size() < 5) nextHist.add(history.get(i));
            }
            String restoredPreset = stringVal(target.get("worldPreset")).trim().toLowerCase();
            if (!VALID_WORLD_PRESETS.contains(restoredPreset)) {
                restoredPreset = "nocturne";
            }
            factBundle.put("visualBible", stringVal(target.get("visualBible")));
            factBundle.put("oneLineThesis", stringVal(target.get("oneLineThesis")));
            factBundle.put("ahaMoment", stringVal(target.get("ahaMoment")));
            factBundle.put("conceptVersion", target.get("version") instanceof Number n ? n.intValue() : 1);
            factBundle.put("lastDirectionHint", stringVal(target.get("directionHint")));
            factBundle.put("conceptHistory", nextHist);
            List<Map<String, Object>> restoredMetaphors = extractMapList(target.get("conceptMetaphors"));
            repository.updateProjectConcepts(userId, projectId, restoredPreset, restoredMetaphors, factBundle, "CONCEPTS_READY");
            return Map.of("ok", true, "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
        }

        String worldPreset = stringVal(body.get("worldPreset")).trim().toLowerCase();
        if (!VALID_WORLD_PRESETS.contains(worldPreset)) {
            worldPreset = stringVal(project.get("worldPreset")).isBlank() ? "nocturne" : stringVal(project.get("worldPreset"));
        }
        List<?> rawMetaphors = body.get("conceptMetaphors") instanceof List<?> l
                ? l
                : (project.get("conceptMetaphors") instanceof List<?> old ? old : List.of());
        List<?> metaphors = rawMetaphors.size() > MAX_SCENE_COUNT
                ? rawMetaphors.subList(0, MAX_SCENE_COUNT)
                : rawMetaphors;
        if (body.containsKey("targetDurationSec")) {
            factBundle.put("targetDurationSec", resolveTargetDurationSec(body, project));
        }
        if (body.containsKey("visualBible")) {
            factBundle.put("visualBible", stringVal(body.get("visualBible")).trim());
        }
        if (body.containsKey("oneLineThesis")) {
            factBundle.put("oneLineThesis", stringVal(body.get("oneLineThesis")).trim());
        }
        if (body.containsKey("ahaMoment")) {
            factBundle.put("ahaMoment", stringVal(body.get("ahaMoment")).trim());
        }
        repository.updateProjectConcepts(userId, projectId, worldPreset, metaphors, factBundle, "CONCEPTS_READY");
        return Map.of("ok", true, "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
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

    @SuppressWarnings("unchecked")
    public Map<String, Object> generateStoryboard(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));

        String km = body != null && body.get("knowledgeMode") != null
                ? stringVal(body.get("knowledgeMode")).trim().toUpperCase()
                : stringVal(project.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(km)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "生成分镜必须指定有效 knowledgeMode（NONE/KB）。", "KNOWLEDGE_MODE_REQUIRED");
        }
        if ("KB".equals(km) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "当前工作区知识库资料为 0，请先上传资料或改选独立创作。", "EMPTY_KNOWLEDGE_BASE");
        }

        String aspectRatio = stringVal(project.get("aspectRatio")).isBlank() ? "16:9" : stringVal(project.get("aspectRatio"));
        String styleIdStr = stringVal(project.get("styleId")).trim();
        String explicitBodyPreset = body != null && body.get("worldPreset") != null
                ? stringVal(body.get("worldPreset")).trim().toLowerCase()
                : "";
        String worldPreset = VALID_WORLD_PRESETS.contains(explicitBodyPreset)
                ? explicitBodyPreset
                : stringVal(project.get("worldPreset"));
        List<?> existingMetaphors = body != null && body.get("conceptMetaphors") instanceof List<?> l
                ? l
                : (project.get("conceptMetaphors") instanceof List<?> old ? old : List.of());
        Map<String, Object> existingFactBundle = project.get("factBundle") instanceof Map<?, ?> fb
                ? new LinkedHashMap<>((Map<String, Object>) fb)
                : new LinkedHashMap<>();
        String existingBible = stringVal(existingFactBundle.get("visualBible"));
        String initialHint = truncateText(stringVal(existingFactBundle.get("directionHint")).trim(), 300);
        String lastAppliedHint = truncateText(stringVal(existingFactBundle.get("lastDirectionHint")).trim(), 300);
        String reqHint = body != null ? truncateText(stringVal(body.get("directionHint")).trim(), 300) : "";
        String effectiveHint = !reqHint.isBlank()
                ? reqHint
                : (!lastAppliedHint.isBlank() ? lastAppliedHint : initialHint);

        String contentTrack = resolveContentTrack(body, project);
        String visualMode = resolveVisualMode(body, project);
        int targetDurationSec = resolveTargetDurationSec(body, project);
        Map<String, Object> style = support.resolveStyleForProject(userId, styleIdStr, worldPreset);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("projectId", projectId);
        payload.put("topic", project.get("topic"));
        payload.put("knowledgeMode", km);
        payload.put("contentTrack", contentTrack);
        payload.put("visualMode", visualMode);
        payload.put("targetDurationSec", targetDurationSec);
        payload.put("audioMode", project.get("audioMode"));
        payload.put("aspectRatio", aspectRatio);
        boolean isAutoWorldPreset = styleIdStr.isBlank() && Boolean.TRUE.equals(existingFactBundle.get("autoWorldPreset"));
        payload.put("worldPreset", (isAutoWorldPreset && !VALID_WORLD_PRESETS.contains(explicitBodyPreset) && existingMetaphors.isEmpty()) ? "" : worldPreset);
        payload.put("conceptMetaphors", existingMetaphors);
        payload.put("skipConcepts", body != null && Boolean.TRUE.equals(body.get("skipConcepts")));
        payload.put("visualBible", existingBible);
        if (!effectiveHint.isBlank()) {
            payload.put("directionHint", effectiveHint);
        }
        payload.put("referenceText", project.getOrDefault("referenceText", ""));
        payload.put("bgmId", project.get("bgmId"));
        payload.put("bgmBpm", project.get("bgmBpm"));
        payload.put("bgmBeatOffsetMs", project.get("bgmBeatOffsetMs"));
        payload.put("voiceId", project.get("voiceId"));
        int resolvedSceneCount;
        if (body != null && body.get("sceneCount") instanceof Number n && n.intValue() > 0) {
            resolvedSceneCount = Math.max(1, Math.min(MAX_SCENE_COUNT, n.intValue()));
        } else if (!existingMetaphors.isEmpty()) {
            resolvedSceneCount = Math.max(1, Math.min(MAX_SCENE_COUNT, existingMetaphors.size()));
        } else {
            // 0 tells Python to pick scene count from targetDurationSec (auto 2-6 or explicit tier)
            resolvedSceneCount = 0;
        }
        boolean synthesizeTts = (body == null || body.get("synthesizeTts") == null)
                ? "narrated".equals(project.get("audioMode"))
                : Boolean.TRUE.equals(body.get("synthesizeTts"));
        payload.put("sceneCount", resolvedSceneCount);
        payload.put("synthesizeTts", synthesizeTts);
        payload.put("styleName", stringVal(project.get("styleId")).isBlank() ? "" : stringVal(style.get("name")));
        payload.put("styleMeta", style.getOrDefault("meta", Map.of()));

        boolean useLlm = body == null || body.get("useLlm") == null || Boolean.TRUE.equals(body.get("useLlm"));
        Map<String, Object> res = support.runWithOptionalLlmGuard(userId, "视频分镜策划", useLlm, false, Map.of("projectId", projectId), null, (llmCfg, traceId) -> {
            if (llmCfg != null) payload.put("llmConfig", llmCfg);
            return pythonVideoClient.generateStoryboard(payload, traceId);
        });

        List<Map<String, Object>> rawScenes = res.get("scenes") instanceof List<?> list
                ? (List<Map<String, Object>>) list
                : List.of();
        List<Map<String, Object>> prepared = new ArrayList<>();
        for (int i = 0; i < rawScenes.size(); i++) {
            Map<String, Object> s = new LinkedHashMap<>(rawScenes.get(i));
            s.put("id", "vsc_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12));
            s.put("sceneOrder", i + 1);
            prepared.add(s);
        }

        // Preserve existing concept planning metadata (conceptHistory, conceptVersion, oneLineThesis, ahaMoment, lastDirectionHint)
        Map<String, Object> factBundle = new LinkedHashMap<>(existingFactBundle);
        if (res.get("factBundle") instanceof Map<?, ?> fb) {
            factBundle.putAll((Map<String, Object>) fb);
        }
        factBundle.put("contentTrack", contentTrack);
        factBundle.put("visualMode", visualMode);
        factBundle.put("targetDurationSec", targetDurationSec);
        factBundle.put("subtitleStyle", VideoCinemaOptions.resolveSubtitleStyle(body, project));
        if (!stringVal(res.get("sharedVisualCode")).isBlank()) factBundle.put("sharedVisualCode", stringVal(res.get("sharedVisualCode")));
        if (!initialHint.isBlank()) factBundle.put("directionHint", initialHint);
        else if (!effectiveHint.isBlank()) factBundle.put("directionHint", effectiveHint);
        if (!reqHint.isBlank()) {
            factBundle.put("lastDirectionHint", reqHint);
        }
        String visualBible = stringVal(res.get("visualBible"));
        if (!visualBible.isBlank()) {
            factBundle.put("visualBible", visualBible);
        }
        if (!stringVal(res.get("oneLineThesis")).isBlank()) {
            factBundle.put("oneLineThesis", stringVal(res.get("oneLineThesis")));
        }
        if (!stringVal(res.get("ahaMoment")).isBlank()) {
            factBundle.put("ahaMoment", stringVal(res.get("ahaMoment")));
        }
        String finalPreset = stringVal(res.get("worldPreset")).isBlank() ? (worldPreset.isBlank() ? "nocturne" : worldPreset) : stringVal(res.get("worldPreset"));
        List<?> finalMetaphors = res.get("conceptMetaphors") instanceof List<?> l && !l.isEmpty() ? l : existingMetaphors;

        support.bindRecommendedStyleIfAuto(userId, projectId, project, stringVal(res.get("recommendedStyleSlug")).trim());
        repository.updateProjectConcepts(userId, projectId, finalPreset, finalMetaphors, factBundle, "STORYBOARD_READY");
        repository.replaceProjectScenes(userId, projectId, prepared);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("worldPreset", finalPreset);
        out.put("conceptMetaphors", finalMetaphors);
        out.put("factBundle", factBundle);
        out.put("visualBible", visualBible);
        out.put("validationWarnings", res.get("validationWarnings") instanceof List<?> w ? w : List.of());
        out.put("project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
        out.put("scenes", repository.listScenes(userId, projectId).stream().map(support::signSceneUrls).toList());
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
