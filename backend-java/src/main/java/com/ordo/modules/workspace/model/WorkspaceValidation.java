package com.ordo.modules.workspace.model;

import com.ordo.common.ApiException;

import java.net.URI;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

public final class WorkspaceValidation {

    public static final int MAX_SOURCES = 2000;
    public static final int MAX_ITEMS = 10000;
    public static final int MAX_EVENTS = 5000;
    public static final int MAX_PLAYBOOK_TOTAL = 20;
    public static final int MAX_PLAYBOOK_ENABLED = 10;
    public static final int MAX_DIAGNOSES = 5;
    public static final int MAX_SOURCE_CHARS = 20000;
    public static final int MAX_PLATFORM_COUNT = 6;
    public static final int MAX_PLATFORM_ITEM_LEN = 20;
    public static final int MAX_METRICS_HISTORY = 90;

    public static final Set<String> ALLOWED_SOURCE_TYPES = Set.of("text", "video_transcript", "manual_post", "image_ocr");
    public static final List<String> PLAYBOOK_SCOPES = List.of("planning", "idea", "draft");
    public static final Set<String> ALLOWED_METRIC_SOURCES = Set.of("manual", "xiaohongshu_export", "table_paste");

    public static final ZoneId BEIJING_ZONE = ZoneId.of("Asia/Shanghai");
    private static final DateTimeFormatter DAY_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd").withZone(BEIJING_ZONE);
    private static final Pattern PLATFORM_ITEM_RE = Pattern.compile("^[A-Za-z0-9\\u4e00-\\u9fff]+(?: [A-Za-z0-9\\u4e00-\\u9fff]+)*$");

    private WorkspaceValidation() {
    }

    public static String nowIso() {
        return Instant.now().toString();
    }

    public static String formatIso(Instant instant) {
        return instant == null ? null : instant.toString();
    }

    public static Instant parseInstantOrNull(Object value) {
        if (!(value instanceof String s) || s.isBlank()) {
            return null;
        }
        String clean = s.trim();
        try {
            return OffsetDateTime.parse(clean).toInstant();
        } catch (Exception ex) {
            try {
                return Instant.parse(clean);
            } catch (Exception ignored) {
                return null;
            }
        }
    }

    public static String beijingDayKey(Instant instant) {
        return DAY_FMT.format(instant == null ? Instant.now() : instant);
    }

    public static String beijingDayKey(String iso) {
        if (iso == null || iso.isBlank()) {
            return beijingDayKey(Instant.now());
        }
        try {
            return DAY_FMT.format(OffsetDateTime.parse(iso).toInstant());
        } catch (Exception ex) {
            try {
                return DAY_FMT.format(Instant.parse(iso));
            } catch (Exception ignored) {
                return beijingDayKey(Instant.now());
            }
        }
    }

    public static String requireText(Object value, String label, int max) {
        return text(value, label, max, true);
    }

    public static String optionalText(Object value, String label, int max) {
        if (value == null) {
            return "";
        }
        return text(value, label, max, false);
    }

    public static String text(Object value, String label, int max, boolean required) {
        if (!(value instanceof String str)) {
            throw ApiException.badRequest(label + "必须是文字。");
        }
        String result = str.trim();
        if (required && result.isEmpty()) {
            throw ApiException.badRequest("请填写" + label + "。");
        }
        if (result.length() > max) {
            throw ApiException.badRequest(label + "最多 " + max + " 个字符。");
        }
        if (result.indexOf('\0') >= 0) {
            throw ApiException.badRequest(label + "不能包含空字符。");
        }
        return result;
    }

    public static String validatePlatformList(Object value) {
        if (!(value instanceof String str)) {
            throw ApiException.badRequest("发布平台必须是文字。");
        }
        String trimmed = str.trim();
        if (trimmed.isEmpty()) {
            throw ApiException.badRequest("请至少选择一个发布平台。");
        }
        if (trimmed.length() > 100) {
            throw ApiException.badRequest("发布平台总长度最多 100 个字符。");
        }
        if (trimmed.indexOf('\0') >= 0 || trimmed.indexOf('\r') >= 0 || trimmed.indexOf('\n') >= 0 || trimmed.indexOf('\t') >= 0) {
            throw ApiException.badRequest("发布平台不能包含换行或控制字符。");
        }
        String[] rawParts = trimmed.split("、", -1);
        List<String> cleaned = new ArrayList<>();
        Set<String> seen = new LinkedHashSet<>();
        for (String part : rawParts) {
            String item = part.trim();
            if (item.isEmpty()) {
                throw ApiException.badRequest("发布平台格式无效，请不要包含多余的顿号或空项。");
            }
            if (item.codePointCount(0, item.length()) > MAX_PLATFORM_ITEM_LEN) {
                throw ApiException.badRequest("单个发布平台名称最多 " + MAX_PLATFORM_ITEM_LEN + " 个字。");
            }
            if (!PLATFORM_ITEM_RE.matcher(item).matches()) {
                throw ApiException.badRequest("发布平台仅允许输入中文、英文字母、数字和词间空格，不能包含标点、特殊符号或表情。");
            }
            if (seen.add(item)) {
                cleaned.add(item);
            }
        }
        if (cleaned.isEmpty()) {
            throw ApiException.badRequest("请至少选择一个发布平台。");
        }
        if (cleaned.size() > MAX_PLATFORM_COUNT) {
            throw ApiException.badRequest("最多选择 " + MAX_PLATFORM_COUNT + " 个发布平台。");
        }
        String joined = String.join("、", cleaned);
        if (joined.length() > 100) {
            throw ApiException.badRequest("发布平台总长度最多 100 个字符。");
        }
        return joined;
    }

    public static int requireInt(Object value, String label, int min, int max) {
        if (!(value instanceof Number num) || value instanceof Double || value instanceof Float) {
            if (value instanceof Number n) {
                double d = n.doubleValue();
                if (!Double.isFinite(d) || Math.floor(d) != d) {
                    throw ApiException.badRequest(label + "须为 " + min + " 到 " + max + " 之间的整数。");
                }
                long lv = (long) d;
                if (lv < min || lv > max) {
                    throw ApiException.badRequest(label + "须为 " + min + " 到 " + max + " 之间的整数。");
                }
                return (int) lv;
            }
            throw ApiException.badRequest(label + "须为 " + min + " 到 " + max + " 之间的整数。");
        }
        long lv = num.longValue();
        if (lv < min || lv > max) {
            throw ApiException.badRequest(label + "须为 " + min + " 到 " + max + " 之间的整数。");
        }
        return (int) lv;
    }

    public static Integer optionalInt(Object value, String label, int min, int max) {
        if (value == null) {
            return null;
        }
        if (value instanceof String s && s.isEmpty()) {
            return null;
        }
        return requireInt(value, label, min, max);
    }

    public static Double optionalUnitFloat(Object value, String label) {
        if (value == null) {
            return null;
        }
        if (value instanceof String s && s.isEmpty()) {
            return null;
        }
        if (!(value instanceof Number num)) {
            throw ApiException.badRequest(label + "须为 0 到 1 之间的小数。");
        }
        double d = num.doubleValue();
        if (!Double.isFinite(d) || d < 0.0 || d > 1.0) {
            throw ApiException.badRequest(label + "须为 0 到 1 之间的小数。");
        }
        return Math.round(d * 1_000_000.0) / 1_000_000.0;
    }

    public static String optionalIsoDate(Object value, String label) {
        if (value == null) {
            return null;
        }
        if (!(value instanceof String s)) {
            throw ApiException.badRequest(label + "格式无效。");
        }
        String clean = s.trim();
        if (clean.isEmpty()) {
            return null;
        }
        try {
            return OffsetDateTime.parse(clean).toInstant().toString();
        } catch (Exception ex) {
            try {
                return Instant.parse(clean).toString();
            } catch (Exception ignored) {
                throw ApiException.badRequest(label + "不是有效时间。");
            }
        }
    }

    public static String validateHttpsUrl(Object value, boolean required) {
        String result = text(value == null ? "" : value, "链接", 2000, required);
        if (result.isEmpty()) {
            return "";
        }
        URI uri;
        try {
            uri = URI.create(result);
        } catch (Exception ex) {
            throw ApiException.badRequest("请输入完整的 HTTPS 网页链接。");
        }
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null || uri.getHost().isBlank() || uri.getRawUserInfo() != null) {
            throw ApiException.badRequest("仅接受不包含账号密码的 HTTPS 网页链接。");
        }
        return uri.toASCIIString();
    }

    public static List<String> normalizePlaybookScope(Object raw) {
        if (raw == null) {
            return new ArrayList<>(PLAYBOOK_SCOPES);
        }
        if (!(raw instanceof List<?> list)) {
            throw ApiException.badRequest("适用环节格式无效。");
        }
        Set<String> clean = new LinkedHashSet<>();
        for (Object elem : list) {
            if (!(elem instanceof String s) || !PLAYBOOK_SCOPES.contains(s)) {
                throw ApiException.badRequest("适用环节只能包含 planning、idea 或 draft。");
            }
            clean.add(s);
        }
        if (clean.isEmpty() || clean.size() != list.size()) {
            throw ApiException.badRequest("适用环节只能包含 planning、idea 或 draft。");
        }
        return new ArrayList<>(clean);
    }

    public static String serializePlaybookScope(List<String> scope) {
        if (scope == null || scope.isEmpty()) {
            return String.join(",", PLAYBOOK_SCOPES);
        }
        return String.join(",", scope);
    }

    public static List<String> deserializePlaybookScope(String raw) {
        if (raw == null || raw.isBlank() || "all".equalsIgnoreCase(raw.trim())) {
            return new ArrayList<>(PLAYBOOK_SCOPES);
        }
        List<String> out = new ArrayList<>();
        for (String part : raw.split(",")) {
            String p = part.trim();
            if (PLAYBOOK_SCOPES.contains(p) && !out.contains(p)) {
                out.add(p);
            }
        }
        return out.isEmpty() ? new ArrayList<>(PLAYBOOK_SCOPES) : out;
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> buildMetricsSnapshot(
            Map<String, Object> body,
            Map<String, Object> existingMetrics,
            String defaultSource
    ) {
        String source = body.get("source") instanceof String s && ALLOWED_METRIC_SOURCES.contains(s)
                ? s
                : defaultSource;
        String recordedAt = nowIso();

        int views = requireInt(body.get("views"), "浏览量", 0, 1_000_000_000);
        int likes = requireInt(body.get("likes"), "点赞数", 0, 1_000_000_000);
        int comments = requireInt(body.get("comments"), "评论数", 0, 1_000_000_000);
        int saves = requireInt(body.get("saves"), "收藏数", 0, 1_000_000_000);

        Integer impressions = body.containsKey("impressions")
                ? optionalInt(body.get("impressions"), "曝光量", 0, 1_000_000_000)
                : existingInt(existingMetrics, "impressions");
        Double coverCtr = body.containsKey("coverCtr")
                ? optionalUnitFloat(body.get("coverCtr"), "封面点击率")
                : existingDouble(existingMetrics, "coverCtr");
        Integer shares = body.containsKey("shares")
                ? optionalInt(body.get("shares"), "分享数", 0, 1_000_000_000)
                : existingInt(existingMetrics, "shares");
        Integer newFollowers = body.containsKey("newFollowers")
                ? optionalInt(body.get("newFollowers"), "涨粉数", 0, 1_000_000_000)
                : existingInt(existingMetrics, "newFollowers");
        Integer avgWatchSeconds = body.containsKey("avgWatchSeconds")
                ? optionalInt(body.get("avgWatchSeconds"), "人均观看时长", 0, 86400)
                : existingInt(existingMetrics, "avgWatchSeconds");
        Integer danmaku = body.containsKey("danmaku")
                ? optionalInt(body.get("danmaku"), "弹幕数", 0, 1_000_000_000)
                : existingInt(existingMetrics, "danmaku");

        String cleanFormat;
        if (body.containsKey("noteFormat")) {
            String f = optionalText(body.get("noteFormat"), "体裁", 30);
            cleanFormat = f.isEmpty() ? null : f;
        } else {
            cleanFormat = existingMetrics != null && existingMetrics.get("noteFormat") instanceof String s && !s.isEmpty() ? s : null;
        }

        String dayKey = beijingDayKey(recordedAt);
        List<Map<String, Object>> history = new ArrayList<>();
        if (existingMetrics != null && existingMetrics.get("history") instanceof List<?> prevHistory) {
            for (Object item : prevHistory) {
                if (item instanceof Map<?, ?> m) {
                    history.add(new LinkedHashMap<>((Map<String, Object>) m));
                }
            }
        }
        if (history.isEmpty() && existingMetrics != null && existingMetrics.get("views") instanceof Number) {
            String prevRecorded = existingMetrics.get("recordedAt") instanceof String s ? s : recordedAt;
            String prevDate = beijingDayKey(prevRecorded);
            if (!prevDate.equals(dayKey)) {
                Map<String, Object> prevSnap = new LinkedHashMap<>();
                prevSnap.put("date", prevDate);
                prevSnap.put("recordedAt", prevRecorded);
                prevSnap.put("views", existingInt(existingMetrics, "views"));
                prevSnap.put("likes", existingInt(existingMetrics, "likes"));
                prevSnap.put("comments", existingInt(existingMetrics, "comments"));
                prevSnap.put("saves", existingInt(existingMetrics, "saves"));
                prevSnap.put("impressions", existingInt(existingMetrics, "impressions"));
                prevSnap.put("coverCtr", existingDouble(existingMetrics, "coverCtr"));
                prevSnap.put("shares", existingInt(existingMetrics, "shares"));
                prevSnap.put("newFollowers", existingInt(existingMetrics, "newFollowers"));
                prevSnap.put("avgWatchSeconds", existingInt(existingMetrics, "avgWatchSeconds"));
                prevSnap.put("danmaku", existingInt(existingMetrics, "danmaku"));
                prevSnap.put("source", existingMetrics.get("source") instanceof String s ? s : "manual");
                history.add(prevSnap);
            }
        }

        Map<String, Object> daySnapshot = new LinkedHashMap<>();
        daySnapshot.put("date", dayKey);
        daySnapshot.put("recordedAt", recordedAt);
        daySnapshot.put("views", views);
        daySnapshot.put("likes", likes);
        daySnapshot.put("comments", comments);
        daySnapshot.put("saves", saves);
        daySnapshot.put("impressions", impressions);
        daySnapshot.put("coverCtr", coverCtr);
        daySnapshot.put("shares", shares);
        daySnapshot.put("newFollowers", newFollowers);
        daySnapshot.put("avgWatchSeconds", avgWatchSeconds);
        daySnapshot.put("danmaku", danmaku);
        daySnapshot.put("source", source);

        int existingIdx = -1;
        for (int i = 0; i < history.size(); i++) {
            if (dayKey.equals(history.get(i).get("date"))) {
                existingIdx = i;
                break;
            }
        }
        if (existingIdx >= 0) {
            history.set(existingIdx, daySnapshot);
        } else {
            history.add(daySnapshot);
        }

        history.sort(Comparator.comparing(m -> String.valueOf(m.getOrDefault("date", ""))));
        if (history.size() > MAX_METRICS_HISTORY) {
            history = new ArrayList<>(history.subList(history.size() - MAX_METRICS_HISTORY, history.size()));
        }

        Map<String, Object> snapshot = new LinkedHashMap<>();
        snapshot.put("views", views);
        snapshot.put("likes", likes);
        snapshot.put("comments", comments);
        snapshot.put("saves", saves);
        snapshot.put("impressions", impressions);
        snapshot.put("coverCtr", coverCtr);
        snapshot.put("shares", shares);
        snapshot.put("newFollowers", newFollowers);
        snapshot.put("avgWatchSeconds", avgWatchSeconds);
        snapshot.put("danmaku", danmaku);
        snapshot.put("source", source);
        snapshot.put("noteFormat", cleanFormat);
        snapshot.put("recordedAt", recordedAt);
        snapshot.put("history", history);
        return snapshot;
    }

    public static Map<String, Object> calculateTimeBudget(Map<String, Object> profile, List<Map<String, Object>> items) {
        int weeklyHours = profile != null && profile.get("weeklyHours") instanceof Number n ? n.intValue() : 3;
        int usedMinutes = 0;
        int activeCount = 0;
        if (items != null) {
            for (Map<String, Object> item : items) {
                boolean published = "published".equals(item.get("status"));
                boolean archived = Boolean.TRUE.equals(item.get("archived"));
                if (!published && !archived) {
                    activeCount++;
                    if (item.get("estimatedMinutes") instanceof Number m) {
                        usedMinutes += m.intValue();
                    }
                }
            }
        }
        int totalMinutes = weeklyHours * 60;
        int remainingMinutes = Math.max(0, totalMinutes - usedMinutes);
        Map<String, Object> budget = new LinkedHashMap<>();
        budget.put("totalMinutes", totalMinutes);
        budget.put("usedMinutes", usedMinutes);
        budget.put("remainingMinutes", remainingMinutes);
        budget.put("activeCount", activeCount);
        return budget;
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> buildDiagnosisRecord(Map<String, Object> body, Set<String> sourcesSet) {
        if (body == null) {
            throw ApiException.badRequest("诊断记录格式无效。");
        }
        String question = body.containsKey("question") && body.get("question") != null
                ? text(body.get("question"), "提问内容", 1200, false)
                : "";
        int measuredCount = requireInt(body.get("measuredCount"), "诊断样本数", 1, 100000);
        String model = body.containsKey("model") && body.get("model") != null
                ? text(body.get("model"), "模型名称", 80, false)
                : "";
        String provider = body.containsKey("provider") && body.get("provider") != null
                ? text(body.get("provider"), "模型渠道", 60, false)
                : "";
        String directAnswer = requireText(body.get("directAnswer"), "直接回答", 600);
        String coreConclusion = requireText(body.get("coreConclusion"), "核心诊断结论", 240);

        if (!(body.get("comparisons") instanceof List<?> rawComparisons) || rawComparisons.isEmpty() || rawComparisons.size() > 4) {
            throw ApiException.badRequest("好坏对比条目数量须在 1 到 4 条之间。");
        }
        List<Map<String, Object>> comparisons = new ArrayList<>();
        for (int i = 0; i < rawComparisons.size(); i++) {
            if (!(rawComparisons.get(i) instanceof Map<?, ?> entry)) {
                throw ApiException.badRequest("第 " + (i + 1) + " 条对比格式无效。");
            }
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("label", requireText(entry.get("label"), "第 " + (i + 1) + " 条对比标题", 40));
            m.put("detail", requireText(entry.get("detail"), "第 " + (i + 1) + " 条对比说明", 320));
            comparisons.add(m);
        }

        if (!(body.get("concreteFixes") instanceof List<?> rawFixes) || rawFixes.isEmpty() || rawFixes.size() > 4) {
            throw ApiException.badRequest("可抄改法条目数量须在 1 到 4 条之间。");
        }
        List<Map<String, Object>> concreteFixes = new ArrayList<>();
        for (int i = 0; i < rawFixes.size(); i++) {
            if (!(rawFixes.get(i) instanceof Map<?, ?> entry)) {
                throw ApiException.badRequest("第 " + (i + 1) + " 条改法格式无效。");
            }
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("area", requireText(entry.get("area"), "第 " + (i + 1) + " 条改法位置", 40));
            String beforeOrIssue = entry.containsKey("beforeOrIssue") && entry.get("beforeOrIssue") != null
                    ? text(entry.get("beforeOrIssue"), "第 " + (i + 1) + " 条原写法", 200, false)
                    : "";
            m.put("beforeOrIssue", beforeOrIssue);
            m.put("suggestion", requireText(entry.get("suggestion"), "第 " + (i + 1) + " 条改写建议", 360));
            concreteFixes.add(m);
        }

        if (!(body.get("nextTopics") instanceof List<?> rawTopics) || rawTopics.isEmpty() || rawTopics.size() > 3) {
            throw ApiException.badRequest("下篇选题数量须在 1 到 3 条之间。");
        }
        List<Map<String, Object>> nextTopics = new ArrayList<>();
        for (int i = 0; i < rawTopics.size(); i++) {
            if (!(rawTopics.get(i) instanceof Map<?, ?> topic)) {
                throw ApiException.badRequest("第 " + (i + 1) + " 个选题格式无效。");
            }
            Set<String> dedupSourceIds = new LinkedHashSet<>();
            if (topic.get("sourceIds") instanceof List<?> rawIds) {
                for (Object sid : rawIds) {
                    if (sid instanceof String s && sourcesSet.contains(s)) {
                        dedupSourceIds.add(s);
                    }
                }
            }
            List<String> sourceIds = new ArrayList<>(dedupSourceIds);

            List<Map<String, Object>> similarItems = new ArrayList<>();
            if (topic.get("similarItems") instanceof List<?> rawSimilar) {
                int simLimit = Math.min(rawSimilar.size(), 2);
                for (int j = 0; j < simLimit; j++) {
                    if (rawSimilar.get(j) instanceof Map<?, ?> sim
                            && sim.get("title") instanceof String st && !st.trim().isEmpty()) {
                        Map<String, Object> sMap = new LinkedHashMap<>();
                        String simId = sim.get("id") instanceof String sid ? (sid.length() > 100 ? sid.substring(0, 100) : sid) : "";
                        String simTitle = st.trim();
                        if (simTitle.length() > 80) {
                            simTitle = simTitle.substring(0, 80);
                        }
                        String simStatus = sim.get("status") instanceof String ss
                                ? (ss.length() > 20 ? ss.substring(0, 20) : ss)
                                : "published";
                        int similarity = 0;
                        if (sim.get("similarity") instanceof Number num && Double.isFinite(num.doubleValue())) {
                            similarity = Math.max(0, Math.min(100, (int) Math.round(num.doubleValue())));
                        }
                        sMap.put("id", simId);
                        sMap.put("title", simTitle);
                        sMap.put("status", simStatus);
                        sMap.put("similarity", similarity);
                        similarItems.add(sMap);
                    }
                }
            }

            String rawGrade = topic.get("evidenceGrade") instanceof String g ? g : null;
            String evidenceGrade = ("strong".equals(rawGrade) || "weak".equals(rawGrade) || "none".equals(rawGrade))
                    ? rawGrade
                    : (sourceIds.isEmpty() ? "none" : "strong");
            String evidenceReason = topic.get("evidenceReason") instanceof String er
                    ? (er.trim().length() > 260 ? er.trim().substring(0, 260) : er.trim())
                    : "";
            Object estObj = topic.get("estimatedMinutes") != null ? topic.get("estimatedMinutes") : 35;

            Map<String, Object> tMap = new LinkedHashMap<>();
            tMap.put("title", requireText(topic.get("title"), "第 " + (i + 1) + " 个选题标题", 120));
            tMap.put("angle", requireText(topic.get("angle"), "第 " + (i + 1) + " 个选题角度", 320));
            tMap.put("reason", requireText(topic.get("reason"), "第 " + (i + 1) + " 个选题依据", 420));
            tMap.put("estimatedMinutes", requireInt(estObj, "第 " + (i + 1) + " 个选题用时", 20, 180));
            tMap.put("sourceIds", sourceIds);
            tMap.put("needsMaterials", sourceIds.isEmpty());
            tMap.put("evidenceGrade", evidenceGrade);
            tMap.put("evidenceSourceType", "knowledge");
            tMap.put("evidenceReason", evidenceReason);
            tMap.put("duplicateRisk", Boolean.TRUE.equals(topic.get("duplicateRisk")));
            tMap.put("similarItems", similarItems);
            tMap.put("autoMatchedSources", Boolean.TRUE.equals(topic.get("autoMatchedSources")));
            nextTopics.add(tMap);
        }

        List<Map<String, Object>> suggestedRules = new ArrayList<>();
        Object rawRulesObj = body.get("suggestedRules");
        if (rawRulesObj != null) {
            if (!(rawRulesObj instanceof List<?> rawRules) || rawRules.size() > 2) {
                throw ApiException.badRequest("经验卡建议最多 2 条。");
            }
            for (int i = 0; i < rawRules.size(); i++) {
                if (!(rawRules.get(i) instanceof Map<?, ?> entry)) {
                    throw ApiException.badRequest("第 " + (i + 1) + " 条经验卡建议格式无效。");
                }
                Map<String, Object> rMap = new LinkedHashMap<>();
                rMap.put("rule", requireText(entry.get("rule"), "第 " + (i + 1) + " 条经验规则", 120));
                rMap.put("evidence", entry.containsKey("evidence") && entry.get("evidence") != null
                        ? text(entry.get("evidence"), "第 " + (i + 1) + " 条经验依据", 160, false)
                        : "");
                rMap.put("reason", entry.containsKey("reason") && entry.get("reason") != null
                        ? text(entry.get("reason"), "第 " + (i + 1) + " 条推荐理由", 200, false)
                        : "");
                suggestedRules.add(rMap);
            }
        }

        List<Map<String, Object>> staleRuleHints = new ArrayList<>();
        Object rawStaleObj = body.get("staleRuleHints");
        if (rawStaleObj != null) {
            if (!(rawStaleObj instanceof List<?> rawStale) || rawStale.size() > 3) {
                throw ApiException.badRequest("旧经验淘汰提醒最多 3 条。");
            }
            for (int i = 0; i < rawStale.size(); i++) {
                if (!(rawStale.get(i) instanceof Map<?, ?> entry)) {
                    throw ApiException.badRequest("第 " + (i + 1) + " 条旧经验提醒格式无效。");
                }
                Map<String, Object> hMap = new LinkedHashMap<>();
                hMap.put("ruleId", requireText(entry.get("ruleId"), "第 " + (i + 1) + " 条旧经验编号", 100));
                hMap.put("ruleText", requireText(entry.get("ruleText"), "第 " + (i + 1) + " 条旧经验内容", 120));
                hMap.put("advice", requireText(entry.get("advice"), "第 " + (i + 1) + " 条调整建议", 220));
                staleRuleHints.add(hMap);
            }
        }

        Map<String, Object> record = new LinkedHashMap<>();
        record.put("id", java.util.UUID.randomUUID().toString());
        record.put("createdAt", nowIso());
        record.put("question", question);
        record.put("measuredCount", measuredCount);
        record.put("model", model);
        record.put("provider", provider);
        record.put("directAnswer", directAnswer);
        record.put("coreConclusion", coreConclusion);
        record.put("comparisons", comparisons);
        record.put("concreteFixes", concreteFixes);
        record.put("nextTopics", nextTopics);
        record.put("suggestedRules", suggestedRules);
        record.put("staleRuleHints", staleRuleHints);
        return record;
    }

    private static Integer existingInt(Map<String, Object> map, String key) {
        if (map == null) {
            return null;
        }
        Object val = map.get(key);
        return val instanceof Number n ? n.intValue() : null;
    }

    private static Double existingDouble(Map<String, Object> map, String key) {
        if (map == null) {
            return null;
        }
        Object val = map.get(key);
        return val instanceof Number n ? n.doubleValue() : null;
    }
}
