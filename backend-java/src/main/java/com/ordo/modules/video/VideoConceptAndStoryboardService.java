package com.ordo.modules.video;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonVideoClient;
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
import static com.ordo.modules.video.VideoExecutionSupport.VALID_KNOWLEDGE_MODES;
import static com.ordo.modules.video.VideoExecutionSupport.VALID_WORLD_PRESETS;
import static com.ordo.modules.video.VideoExecutionSupport.appendAvoidMetaphors;
import static com.ordo.modules.video.VideoExecutionSupport.extractMapList;
import static com.ordo.modules.video.VideoExecutionSupport.resolveContentTrack;
import static com.ordo.modules.video.VideoExecutionSupport.resolveTargetDurationSec;
import static com.ordo.modules.video.VideoExecutionSupport.resolveVisualMode;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;

/**
 * Orchestrates video concept metaphor planning (generation, history rollback, edits)
 * and AI/template storyboard generation.
 */
@Service
public class VideoConceptAndStoryboardService {

    private final VideoRepository repository;
    private final PythonVideoClient pythonVideoClient;
    private final VideoExecutionSupport support;

    public VideoConceptAndStoryboardService(
            VideoRepository repository,
            PythonVideoClient pythonVideoClient,
            VideoExecutionSupport support
    ) {
        this.repository = repository;
        this.pythonVideoClient = pythonVideoClient;
        this.support = support;
    }

    private String resolveAndValidateKnowledgeMode(
            long userId,
            Map<String, Object> project,
            Map<String, Object> body,
            String requiredMessage
    ) {
        String km = body != null && body.get("knowledgeMode") != null
                ? stringVal(body.get("knowledgeMode")).trim().toUpperCase()
                : stringVal(project.get("knowledgeMode")).trim().toUpperCase();
        if (!VALID_KNOWLEDGE_MODES.contains(km)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, requiredMessage, "KNOWLEDGE_MODE_REQUIRED");
        }
        if ("KB".equals(km) && repository.countKnowledgeSources(userId) == 0) {
            throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "当前工作区知识库资料为 0，请先上传资料或改选独立创作。", "EMPTY_KNOWLEDGE_BASE");
        }
        return km;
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

        String km = resolveAndValidateKnowledgeMode(userId, project, body, "生成具象概念必须指定有效 knowledgeMode（NONE/KB）。");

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
        if (!directionHint.isBlank()) payload.put("directionHint", directionHint);
        if (currentPlan != null && !currentPlan.isEmpty()) payload.put("currentPlan", currentPlan);
        if (!avoidMetaphors.isEmpty()) {
            payload.put("avoidMetaphors", avoidMetaphors.size() > 16 ? avoidMetaphors.subList(0, 16) : avoidMetaphors);
        }
        if (!lockedMetaphors.isEmpty()) payload.put("lockedMetaphors", lockedMetaphors);
        if (regenerateAttempt > 0) payload.put("regenerateAttempt", regenerateAttempt);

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
            if (h.get("version") instanceof Number n) maxHistVer = Math.max(maxHistVer, n.intValue());
            if (nextConceptHistory.size() < 5) nextConceptHistory.add(h);
        }
        factBundle.put("conceptVersion", maxHistVer + 1);
        if (!reqDirectionHint.isBlank()) factBundle.put("lastDirectionHint", reqDirectionHint);
        if (!nextConceptHistory.isEmpty()) factBundle.put("conceptHistory", nextConceptHistory);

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
            if (!VALID_WORLD_PRESETS.contains(restoredPreset)) restoredPreset = "nocturne";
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
        if (body.containsKey("targetDurationSec")) factBundle.put("targetDurationSec", resolveTargetDurationSec(body, project));
        if (body.containsKey("visualBible")) factBundle.put("visualBible", stringVal(body.get("visualBible")).trim());
        if (body.containsKey("oneLineThesis")) factBundle.put("oneLineThesis", stringVal(body.get("oneLineThesis")).trim());
        if (body.containsKey("ahaMoment")) factBundle.put("ahaMoment", stringVal(body.get("ahaMoment")).trim());
        repository.updateProjectConcepts(userId, projectId, worldPreset, metaphors, factBundle, "CONCEPTS_READY");
        return Map.of("ok", true, "project", support.signProjectUrls(repository.findProject(userId, projectId).orElseThrow()));
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> generateStoryboard(long userId, String projectId, Map<String, Object> body) {
        Map<String, Object> project = repository.findProject(userId, projectId)
                .orElseThrow(() -> ApiException.notFound("视频项目不存在。"));

        String km = resolveAndValidateKnowledgeMode(userId, project, body, "生成分镜必须指定有效 knowledgeMode（NONE/KB）。");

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
        if (!effectiveHint.isBlank()) payload.put("directionHint", effectiveHint);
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
        if (!reqHint.isBlank()) factBundle.put("lastDirectionHint", reqHint);
        String visualBible = stringVal(res.get("visualBible"));
        if (!visualBible.isBlank()) factBundle.put("visualBible", visualBible);
        if (!stringVal(res.get("oneLineThesis")).isBlank()) factBundle.put("oneLineThesis", stringVal(res.get("oneLineThesis")));
        if (!stringVal(res.get("ahaMoment")).isBlank()) factBundle.put("ahaMoment", stringVal(res.get("ahaMoment")));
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
}
