package com.ordo.modules.workspace.service;

import com.ordo.common.ApiException;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.net.URI;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Workspace JSON backup export and strictly validated atomic import-backup restore.
 * Validation matches store.mjs validStoredState() to ensure seamless v1 -> v2 migration.
 */
@Service
public class WorkspaceBackupService {

    private static final Set<String> VALID_SOURCE_KINDS = Set.of("builtin", "user");
    private static final Set<String> VALID_ITEM_STATUSES = Set.of("idea", "draft", "reviewed", "approved", "published");
    private static final Set<String> VALID_CHECK_LEVELS = Set.of("pass", "warning", "blocker");
    private static final Set<String> VALID_QUERY_SOURCES = Set.of("model", "fallback:title", "bound:direct");
    private static final Set<String> VALID_VERSION_SOURCES = Set.of("manual", "ai-draft", "ai-refine", "restore");
    private static final Pattern DAY_KEY_RE = Pattern.compile("^\\d{4}-\\d{2}-\\d{2}$");

    private final WorkspaceRepository repository;
    private final ApplicationEventPublisher eventPublisher;

    public WorkspaceBackupService(WorkspaceRepository repository, ApplicationEventPublisher eventPublisher) {
        this.repository = repository;
        this.eventPublisher = eventPublisher;
    }

    @Transactional
    public Map<String, Object> exportWorkspace(long userId) {
        return repository.loadState(userId);
    }

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> importBackup(long userId, Map<String, Object> input) {
        if (!isValidStoredState(input)) {
            throw ApiException.badRequest("备份文件格式无效、缺少必填字段或超出存储上限，未覆盖当前工作区。");
        }
        repository.ensureUserWorkspaceInitialized(userId);

        Map<String, Object> restored = new LinkedHashMap<>(input);
        List<Map<String, Object>> sources = (List<Map<String, Object>>) input.get("sources");
        List<Map<String, Object>> items = (List<Map<String, Object>>) input.get("items");

        List<Map<String, Object>> nextEvents = new ArrayList<>();
        Map<String, Object> restoreEvent = new LinkedHashMap<>();
        restoreEvent.put("id", UUID.randomUUID().toString());
        restoreEvent.put("type", "restore-backup");
        restoreEvent.put("message", "已从本地备份文件恢复工作区数据（共 " + sources.size() + " 份资料、" + items.size() + " 条内容）。");
        restoreEvent.put("createdAt", WorkspaceValidation.nowIso());
        nextEvents.add(restoreEvent);

        if (input.get("events") instanceof List<?> prevEvents) {
            for (Object e : prevEvents) {
                if (nextEvents.size() >= WorkspaceValidation.MAX_EVENTS) {
                    break;
                }
                if (e instanceof Map<?, ?> em) {
                    nextEvents.add((Map<String, Object>) em);
                }
            }
        }
        restored.put("events", nextEvents);

        List<String> importedSourceIds = repository.replaceAllWorkspaceData(userId, restored);
        for (String sourceId : importedSourceIds) {
            eventPublisher.publishEvent(new SourceIndexRequestedEvent(userId, sourceId, "import-backup"));
        }
        return repository.loadState(userId);
    }

    @SuppressWarnings("unchecked")
    public static boolean isValidStoredState(Map<String, Object> state) {
        if (state == null) {
            return false;
        }
        if (!isIntInRange(state.get("schemaVersion"), 1, 1) || !"template".equals(state.get("mode"))) {
            return false;
        }
        if (!(state.get("profile") instanceof Map<?, ?> profile)) {
            return false;
        }
        if (!isStr(profile.get("name"), 80, false)
                || !isStr(profile.get("audience"), 300, false)
                || !isStr(profile.get("positioning"), 600, false)
                || !isStr(profile.get("platform"), 100, false)
                || !isStr(profile.get("tone"), 300, false)
                || !isStr(profile.get("goal"), 600, false)
                || !isIntInRange(profile.get("weeklyHours"), 1, 40)) {
            return false;
        }
        if (profile.containsKey("writingRules") && profile.get("writingRules") != null
                && !isStr(profile.get("writingRules"), 600, true)) {
            return false;
        }

        if (!(state.get("sources") instanceof List<?> sources) || sources.size() > WorkspaceValidation.MAX_SOURCES
                || !(state.get("items") instanceof List<?> items) || items.size() > WorkspaceValidation.MAX_ITEMS
                || !(state.get("events") instanceof List<?> events) || events.size() > WorkspaceValidation.MAX_EVENTS) {
            return false;
        }

        Set<String> sourceIds = new HashSet<>();
        for (Object sObj : sources) {
            if (!(sObj instanceof Map<?, ?> s)) {
                return false;
            }
            if (!isStr(s.get("id"), 100, false)
                    || !isStr(s.get("title"), 200, false)
                    || !isStr(s.get("content"), 20000, false)
                    || !(s.get("kind") instanceof String k && VALID_SOURCE_KINDS.contains(k))
                    || !isValidDate(s.get("createdAt"))) {
                return false;
            }
            if (s.containsKey("sourceType") && s.get("sourceType") != null) {
                if (!(s.get("sourceType") instanceof String st && WorkspaceValidation.ALLOWED_SOURCE_TYPES.contains(st))) {
                    return false;
                }
            }
            Object urlVal = s.get("url");
            if (!"".equals(urlVal) && !isValidHttpsUrl(urlVal)) {
                return false;
            }
            if (!sourceIds.add((String) s.get("id"))) {
                return false;
            }
        }

        Set<String> itemIds = new HashSet<>();
        for (Object iObj : items) {
            if (!(iObj instanceof Map<?, ?> item)) {
                return false;
            }
            if (!isStr(item.get("id"), 100, false)
                    || !isStr(item.get("title"), 200, false)
                    || !isStr(item.get("body"), 20000, true)
                    || !isStr(item.get("angle"), 2000, false)
                    || !isStr(item.get("reason"), 2000, false)
                    || !isIntInRange(item.get("estimatedMinutes"), 1, 10000)
                    || !isIntInRange(item.get("revision"), 0, Integer.MAX_VALUE)
                    || !(item.get("status") instanceof String status && VALID_ITEM_STATUSES.contains(status))
                    || !isValidDate(item.get("createdAt"))
                    || !isValidDate(item.get("updatedAt"))
                    || !(item.get("sourceIds") instanceof List<?> rawSids)) {
                return false;
            }
            for (Object sid : rawSids) {
                if (!(sid instanceof String strSid) || !sourceIds.contains(strSid)) {
                    return false;
                }
            }
            if (item.containsKey("archived") && item.get("archived") != null && !(item.get("archived") instanceof Boolean)) {
                return false;
            }
            if (item.containsKey("externalRecord") && item.get("externalRecord") != null && !(item.get("externalRecord") instanceof Boolean)) {
                return false;
            }
            if (item.containsKey("noteFormat") && item.get("noteFormat") != null && !isStr(item.get("noteFormat"), 30, true)) {
                return false;
            }
            if (item.containsKey("publishedTitle") && item.get("publishedTitle") != null && !isStr(item.get("publishedTitle"), 200, true)) {
                return false;
            }

            int revision = ((Number) item.get("revision")).intValue();
            Object reviewObj = item.get("review");
            Map<String, Object> review = null;
            if (reviewObj != null) {
                if (!(reviewObj instanceof Map<?, ?> rm)) {
                    return false;
                }
                review = (Map<String, Object>) rm;
                if (!isIntInRange(review.get("revision"), 0, revision)
                        || !isValidDate(review.get("createdAt"))
                        || !(review.get("checks") instanceof List<?> checks)) {
                    return false;
                }
                for (Object cObj : checks) {
                    if (!(cObj instanceof Map<?, ?> cm)
                            || !(cm.get("level") instanceof String lv && VALID_CHECK_LEVELS.contains(lv))
                            || !isStr(cm.get("message"), 2000, false)) {
                        return false;
                    }
                }
            }

            boolean externalRecord = Boolean.TRUE.equals(item.get("externalRecord"));
            Object publishedUrl = item.get("publishedUrl");
            Object publishedAt = item.get("publishedAt");
            Object metricsObj = item.get("metrics");

            if (externalRecord) {
                if (!"published".equals(status) || review != null || publishedUrl != null || !isValidDate(publishedAt)) {
                    return false;
                }
            } else {
                if ("reviewed".equals(status) || "approved".equals(status) || "published".equals(status)) {
                    if (review == null || ((Number) review.get("revision")).intValue() != revision) {
                        return false;
                    }
                }
                if ("approved".equals(status) || "published".equals(status)) {
                    List<?> checks = (List<?>) review.get("checks");
                    for (Object cObj : checks) {
                        if (cObj instanceof Map<?, ?> cm && "blocker".equals(cm.get("level"))) {
                            return false;
                        }
                    }
                }
                if ("published".equals(status)) {
                    if ((publishedUrl != null && !isValidHttpsUrl(publishedUrl)) || !isValidDate(publishedAt)) {
                        return false;
                    }
                } else {
                    if (publishedUrl != null || publishedAt != null || metricsObj != null) {
                        return false;
                    }
                }
            }

            if (metricsObj != null) {
                if (!(metricsObj instanceof Map<?, ?> metrics) || !isValidMetricCore(metrics)) {
                    return false;
                }
                if (metrics.containsKey("noteFormat") && metrics.get("noteFormat") != null
                        && !isStr(metrics.get("noteFormat"), 30, true)) {
                    return false;
                }
                if (metrics.containsKey("history") && metrics.get("history") != null) {
                    if (!(metrics.get("history") instanceof List<?> hist) || hist.size() > WorkspaceValidation.MAX_METRICS_HISTORY) {
                        return false;
                    }
                    for (Object hObj : hist) {
                        if (!(hObj instanceof Map<?, ?> hm)
                                || !(hm.get("date") instanceof String ds && DAY_KEY_RE.matcher(ds).matches())
                                || !isValidMetricCore(hm)) {
                            return false;
                        }
                    }
                }
            }

            if (item.containsKey("ai") && item.get("ai") != null && !isValidAiMeta(item.get("ai"))) {
                return false;
            }
            if (item.containsKey("versions") && item.get("versions") != null && !isValidVersions(item.get("versions"))) {
                return false;
            }
            if (!itemIds.add((String) item.get("id"))) {
                return false;
            }
        }

        if (state.containsKey("playbook") && state.get("playbook") != null) {
            if (!(state.get("playbook") instanceof List<?> pbList) || pbList.size() > WorkspaceValidation.MAX_PLAYBOOK_TOTAL) {
                return false;
            }
            int enabledCount = 0;
            Set<String> pbIds = new HashSet<>();
            for (Object pObj : pbList) {
                if (!(pObj instanceof Map<?, ?> p)) {
                    return false;
                }
                if (!isStr(p.get("id"), 100, false)
                        || !isStr(p.get("rule"), 120, false)
                        || !isStr(p.get("evidence"), 160, true)
                        || !(p.get("enabled") instanceof Boolean enabled)
                        || !(p.get("scope") instanceof List<?> scope) || scope.isEmpty() || scope.size() > 3
                        || !isValidDate(p.get("createdAt"))
                        || !isValidDate(p.get("updatedAt"))) {
                    return false;
                }
                for (Object sc : scope) {
                    if (!(sc instanceof String s && WorkspaceValidation.PLAYBOOK_SCOPES.contains(s))) {
                        return false;
                    }
                }
                if (enabled) {
                    enabledCount++;
                }
                if (!pbIds.add((String) p.get("id"))) {
                    return false;
                }
            }
            if (enabledCount > WorkspaceValidation.MAX_PLAYBOOK_ENABLED) {
                return false;
            }
        }

        if (state.containsKey("diagnoses") && state.get("diagnoses") != null) {
            if (!(state.get("diagnoses") instanceof List<?> diagList) || diagList.size() > WorkspaceValidation.MAX_DIAGNOSES) {
                return false;
            }
            Set<String> diagIds = new HashSet<>();
            for (Object dObj : diagList) {
                if (!(dObj instanceof Map<?, ?> d) || !isValidDiagnosis(d)) {
                    return false;
                }
                if (!diagIds.add((String) d.get("id"))) {
                    return false;
                }
            }
        }

        for (Object eObj : events) {
            if (!(eObj instanceof Map<?, ?> e)
                    || !isStr(e.get("id"), 100, false)
                    || !isStr(e.get("type"), 100, false)
                    || !isStr(e.get("message"), 4000, false)
                    || !isValidDate(e.get("createdAt"))) {
                return false;
            }
        }
        return true;
    }

    private static boolean isValidMetricCore(Map<?, ?> entry) {
        if (!isValidDate(entry.get("recordedAt"))
                || !isIntInRange(entry.get("views"), 0, 1_000_000_000)
                || !isIntInRange(entry.get("likes"), 0, 1_000_000_000)
                || !isIntInRange(entry.get("comments"), 0, 1_000_000_000)
                || !isIntInRange(entry.get("saves"), 0, 1_000_000_000)) {
            return false;
        }
        for (String optInt : List.of("impressions", "shares", "newFollowers", "danmaku")) {
            if (entry.containsKey(optInt) && entry.get(optInt) != null
                    && !isIntInRange(entry.get(optInt), 0, 1_000_000_000)) {
                return false;
            }
        }
        if (entry.containsKey("avgWatchSeconds") && entry.get("avgWatchSeconds") != null
                && !isIntInRange(entry.get("avgWatchSeconds"), 0, 86400)) {
            return false;
        }
        if (entry.containsKey("coverCtr") && entry.get("coverCtr") != null) {
            if (!(entry.get("coverCtr") instanceof Number n)) {
                return false;
            }
            double d = n.doubleValue();
            if (!Double.isFinite(d) || d < 0.0 || d > 1.0) {
                return false;
            }
        }
        if (entry.containsKey("source") && entry.get("source") != null) {
            if (!(entry.get("source") instanceof String s && WorkspaceValidation.ALLOWED_METRIC_SOURCES.contains(s))) {
                return false;
            }
        }
        return true;
    }

    private static boolean isValidAiMeta(Object aiObj) {
        if (!(aiObj instanceof Map<?, ?> ai)) {
            return false;
        }
        if (!isStr(ai.get("provider"), 40, false)
                || !isStr(ai.get("model"), 80, false)
                || !isValidDate(ai.get("createdAt"))) {
            return false;
        }
        if (!(ai.get("cautions") instanceof List<?> cautions) || cautions.size() > 12) {
            return false;
        }
        for (Object c : cautions) {
            if (!isStr(c, 600, false)) {
                return false;
            }
        }
        if (!(ai.get("toolTrace") instanceof List<?> trace) || trace.size() > 5) {
            return false;
        }
        for (Object t : trace) {
            if (!(t instanceof Map<?, ?> tm) || !isStr(tm.get("tool"), 80, false) || !isStr(tm.get("summary"), 2000, false)) {
                return false;
            }
        }
        if (!(ai.get("usage") instanceof List<?> usage) || usage.size() > 2) {
            return false;
        }
        for (Object u : usage) {
            if (!(u instanceof Map<?, ?> um)
                    || !isIntInRange(um.get("promptTokens"), 0, 1_000_000_000)
                    || !isIntInRange(um.get("completionTokens"), 0, 1_000_000_000)
                    || !isIntInRange(um.get("totalTokens"), 0, 2_000_000_000)) {
                return false;
            }
        }
        if (!(ai.get("requestIds") instanceof List<?> reqIds) || reqIds.size() > 2) {
            return false;
        }
        for (Object r : reqIds) {
            if (!isStr(r, 100, false)) {
                return false;
            }
        }
        if (ai.containsKey("query") && ai.get("query") != null && !isStr(ai.get("query"), 80, false)) {
            return false;
        }
        if (ai.containsKey("querySource") && ai.get("querySource") != null) {
            if (!(ai.get("querySource") instanceof String qs && VALID_QUERY_SOURCES.contains(qs))) {
                return false;
            }
        }
        if (ai.containsKey("citations") && ai.get("citations") != null) {
            if (!(ai.get("citations") instanceof List<?> cits) || cits.size() > 20) {
                return false;
            }
            for (Object c : cits) {
                if (!(c instanceof Map<?, ?> cm)
                        || !isIntInRange(cm.get("ref"), 1, 100)
                        || !isStr(cm.get("sourceTitle"), 200, false)
                        || !isStr(cm.get("quote"), 300, false)) {
                    return false;
                }
            }
        }
        if (ai.containsKey("retrievedChunks") && ai.get("retrievedChunks") != null) {
            if (!(ai.get("retrievedChunks") instanceof List<?> chunks) || chunks.size() > 20) {
                return false;
            }
            for (Object c : chunks) {
                if (!(c instanceof Map<?, ?> cm)
                        || !isStr(cm.get("chunkId"), 100, false)
                        || !isStr(cm.get("sourceId"), 100, false)
                        || !isStr(cm.get("sourceTitle"), 200, false)
                        || !isStr(cm.get("text"), 5000, false)) {
                    return false;
                }
            }
        }
        return true;
    }

    private static boolean isValidVersions(Object versionsObj) {
        if (!(versionsObj instanceof List<?> list) || list.size() > 10) {
            return false;
        }
        for (Object vObj : list) {
            if (!(vObj instanceof Map<?, ?> v)
                    || !isStr(v.get("id"), 100, false)
                    || !isIntInRange(v.get("revision"), 0, 1_000_000)
                    || !isStr(v.get("title"), 200, false)
                    || !isStr(v.get("body"), 20000, true)
                    || !(v.get("source") instanceof String src && VALID_VERSION_SOURCES.contains(src))
                    || !isStr(v.get("note"), 200, true)
                    || !isValidDate(v.get("savedAt"))) {
                return false;
            }
        }
        return true;
    }

    private static boolean isValidDiagnosis(Map<?, ?> d) {
        if (!isStr(d.get("id"), 100, false)
                || !isValidDate(d.get("createdAt"))
                || !isStr(d.get("question"), 1200, true)
                || !isIntInRange(d.get("measuredCount"), 1, 100000)
                || !isStr(d.get("model"), 80, true)
                || !isStr(d.get("provider"), 60, true)
                || !isStr(d.get("directAnswer"), 600, false)
                || !isStr(d.get("coreConclusion"), 240, false)) {
            return false;
        }
        if (!(d.get("comparisons") instanceof List<?> comps) || comps.isEmpty() || comps.size() > 4) {
            return false;
        }
        for (Object c : comps) {
            if (!(c instanceof Map<?, ?> cm) || !isStr(cm.get("label"), 40, false) || !isStr(cm.get("detail"), 320, false)) {
                return false;
            }
        }
        if (!(d.get("concreteFixes") instanceof List<?> fixes) || fixes.isEmpty() || fixes.size() > 4) {
            return false;
        }
        for (Object f : fixes) {
            if (!(f instanceof Map<?, ?> fm)
                    || !isStr(fm.get("area"), 40, false)
                    || !isStr(fm.get("beforeOrIssue"), 200, true)
                    || !isStr(fm.get("suggestion"), 360, false)) {
                return false;
            }
        }
        if (!(d.get("nextTopics") instanceof List<?> topics) || topics.isEmpty() || topics.size() > 3) {
            return false;
        }
        for (Object t : topics) {
            if (!(t instanceof Map<?, ?> tm)
                    || !isStr(tm.get("title"), 120, false)
                    || !isStr(tm.get("angle"), 320, false)
                    || !isStr(tm.get("reason"), 420, false)
                    || !isIntInRange(tm.get("estimatedMinutes"), 20, 180)
                    || !(tm.get("sourceIds") instanceof List<?> sids)
                    || !(tm.get("needsMaterials") instanceof Boolean)) {
                return false;
            }
            for (Object sid : sids) {
                if (!isStr(sid, 100, false)) {
                    return false;
                }
            }
        }
        if (!(d.get("suggestedRules") instanceof List<?> rules) || rules.size() > 2) {
            return false;
        }
        for (Object r : rules) {
            if (!(r instanceof Map<?, ?> rm)
                    || !isStr(rm.get("rule"), 120, false)
                    || !isStr(rm.get("evidence"), 160, true)
                    || !isStr(rm.get("reason"), 200, true)) {
                return false;
            }
        }
        if (!(d.get("staleRuleHints") instanceof List<?> hints) || hints.size() > 3) {
            return false;
        }
        for (Object h : hints) {
            if (!(h instanceof Map<?, ?> hm)
                    || !isStr(hm.get("ruleId"), 100, false)
                    || !isStr(hm.get("ruleText"), 120, false)
                    || !isStr(hm.get("advice"), 220, false)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isStr(Object v, int max, boolean allowEmpty) {
        if (!(v instanceof String s)) {
            return false;
        }
        if (!allowEmpty && s.trim().isEmpty()) {
            return false;
        }
        return s.length() <= max && s.indexOf('\0') < 0;
    }

    private static boolean isValidDate(Object v) {
        return WorkspaceValidation.parseInstantOrNull(v) != null;
    }

    private static boolean isIntInRange(Object v, int min, int max) {
        if (!(v instanceof Number n)) {
            return false;
        }
        double d = n.doubleValue();
        if (!Double.isFinite(d) || Math.floor(d) != d) {
            return false;
        }
        long lv = (long) d;
        return lv >= min && lv <= max;
    }

    private static boolean isValidHttpsUrl(Object v) {
        if (!isStr(v, 2000, false)) {
            return false;
        }
        try {
            URI uri = URI.create((String) v);
            return "https".equalsIgnoreCase(uri.getScheme())
                    && uri.getHost() != null
                    && !uri.getHost().isBlank()
                    && uri.getRawUserInfo() == null;
        } catch (Exception ex) {
            return false;
        }
    }
}
