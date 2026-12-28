package com.ordo.modules.video;

import com.ordo.common.ApiException;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static com.ordo.modules.video.VideoExecutionSupport.VALID_SCENE_STATUSES;
import static com.ordo.modules.video.VideoExecutionSupport.extractAppliedInstruction;
import static com.ordo.modules.video.VideoExecutionSupport.stringVal;
import static com.ordo.modules.video.VideoExecutionSupport.truncateText;
import static com.ordo.modules.video.VideoSceneHistoryMemory.buildHistorySnapshot;
import static com.ordo.modules.video.VideoSceneHistoryMemory.extractRejectedMemory;
import static com.ordo.modules.video.VideoSceneHistoryMemory.readCodeHistory;

/**
 * Manages non-destructive scene version rollback, version deletion, and QC warning dismissal.
 */
final class VideoSceneVersionService {

    private final VideoRepository repository;
    private final VideoExecutionSupport support;
    private final VideoPreviewAndStyleService previewService;

    VideoSceneVersionService(
            VideoRepository repository,
            VideoExecutionSupport support,
            VideoPreviewAndStyleService previewService
    ) {
        this.repository = repository;
        this.support = support;
        this.previewService = previewService;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> rollbackSceneCode(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        List<Map<String, Object>> history = readCodeHistory(scene);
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
            nextHistory.add(buildHistorySnapshot(scene, activeCode, currentApplied));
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
        String previewVideoUrl = previewService.tryAutoStitchFullPreview(userId, projectId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("scene", updatedScene);
        if (!previewVideoUrl.isBlank()) out.put("previewVideoUrl", previewVideoUrl);
        return out;
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> deleteSceneVersion(long userId, String sceneId, Map<String, Object> body) {
        Map<String, Object> scene = repository.findScene(userId, sceneId)
                .orElseThrow(() -> ApiException.notFound("单段不存在。"));
        String projectId = stringVal(scene.get("projectId"));
        List<Map<String, Object>> history = readCodeHistory(scene);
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
            String previewVideoUrl = previewService.tryAutoStitchFullPreview(userId, projectId);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("ok", true);
            out.put("deletedTarget", "current");
            out.put("scene", updatedScene);
            if (!previewVideoUrl.isBlank()) out.put("previewVideoUrl", previewVideoUrl);
            return out;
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
    Map<String, Object> dismissSceneQcWarning(long userId, String sceneId) {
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
}
