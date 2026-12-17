package com.ordo.modules.report.service;

import com.ordo.common.ApiException;
import com.ordo.modules.importer.service.MetricsImporterService;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class ReportService {

    private static final Set<String> ALLOWED_PREVIEW_KEYS = Set.of("fileName", "base64", "rawText");

    private final WorkspaceRepository workspaceRepository;
    private final MetricsImporterService metricsImporterService;

    public ReportService(WorkspaceRepository workspaceRepository, MetricsImporterService metricsImporterService) {
        this.workspaceRepository = workspaceRepository;
        this.metricsImporterService = metricsImporterService;
    }

    @Transactional
    public Map<String, Object> getReport(long userId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        List<Map<String, Object>> items = workspaceRepository.listItems(userId);
        return buildReport(items);
    }

    @Transactional
    public Map<String, Object> importPreview(long userId, Map<String, Object> body) {
        if (body == null || body.keySet().stream().anyMatch(k -> !ALLOWED_PREVIEW_KEYS.contains(k))) {
            throw ApiException.badRequest("数据表格解析请求格式无效。");
        }
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        String fileName = body.get("fileName") instanceof String s ? s : "";
        String base64 = body.get("base64") instanceof String s ? s : "";
        String rawText = body.get("rawText") instanceof String s ? s : "";

        MetricsImporterService.ExtractedMetrics extracted =
                metricsImporterService.extractMetricsFromInput(fileName, base64, rawText);
        List<Map<String, Object>> items = workspaceRepository.listItems(userId);
        MetricsImporterService.MatchResult matched =
                metricsImporterService.matchImportedMetricRows(extracted.rows(), items);

        Map<String, Object> res = new LinkedHashMap<>();
        res.put("sourceKind", extracted.sourceKind());
        res.put("importedRowCount", extracted.rows().size());
        res.put("matchedCount", matched.matchedCount());
        res.put("unmatchedCount", matched.unmatchedCount());
        res.put("rows", matched.rows());
        return res;
    }

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> importApply(long userId, Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求内容必须是一个对象。");
        }
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        String sourceKind = body.get("sourceKind") instanceof String s
                && ("xiaohongshu_export".equals(s) || "table_paste".equals(s))
                ? s
                : "xiaohongshu_export";

        Object rawUpdates = body.containsKey("updates") ? body.get("updates") : List.of();
        Object rawExternal = body.containsKey("createExternal") ? body.get("createExternal") : List.of();
        if (!(rawUpdates instanceof List<?> updatesList) || !(rawExternal instanceof List<?> externalList)) {
            throw ApiException.badRequest("导入请求中的更新列表或外部记录列表格式无效。");
        }
        if (updatesList.isEmpty() && externalList.isEmpty()) {
            throw ApiException.badRequest("请至少勾选一条需要导入的笔记数据。");
        }
        if (updatesList.size() > 500 || externalList.size() > 500) {
            throw ApiException.badRequest("单次批量导入最多处理 500 条更新与 500 条新增记录。");
        }

        int currentItemCount = workspaceRepository.countItems(userId);
        if (currentItemCount + externalList.size() > WorkspaceValidation.MAX_ITEMS) {
            throw ApiException.badRequest("当前条目加新增外部记录会超过 " + WorkspaceValidation.MAX_ITEMS + " 条上限，请清理归档或分批导入。");
        }

        Set<String> seenIds = new HashSet<>();
        for (Object obj : updatesList) {
            if (!(obj instanceof Map<?, ?> rawMap)) {
                throw ApiException.badRequest("更新条目格式无效。");
            }
            Map<String, Object> entry = (Map<String, Object>) rawMap;
            String itemId = WorkspaceValidation.requireText(entry.get("itemId"), "目标条目编号", 100);
            if (!seenIds.add(itemId)) {
                throw ApiException.badRequest("同一次导入包含重复的目标条目，请合并后再试。");
            }

            Map<String, Object> item = workspaceRepository.findItem(userId, itemId)
                    .filter(row -> !Boolean.TRUE.equals(row.get("archived")))
                    .orElseThrow(() -> ApiException.notFound("找不到对应的活跃内容（" + itemId + "）。"));

            String status = String.valueOf(item.get("status"));
            String title = String.valueOf(item.get("title"));
            if (!"published".equals(status) && !"approved".equals(status)) {
                throw ApiException.badRequest("「" + title + "」尚未完成检查与人工确认（当前：" + status + "），请先在创作空间审核确认，或改导入为外部历史记录。");
            }

            String nextStatus = status;
            String nextPublishedUrl = item.get("publishedUrl") instanceof String s ? s : null;
            String existingPublishedAt = item.get("publishedAt") instanceof String s ? s : null;
            String nextPublishedAtIso = existingPublishedAt;

            if ("approved".equals(status)) {
                validateApprovedReviewForPublish(item, title);
                nextStatus = "published";
                String entryPubAt = WorkspaceValidation.optionalIsoDate(entry.get("publishedAt"), "首次发布时间");
                nextPublishedAtIso = entryPubAt != null
                        ? entryPubAt
                        : (existingPublishedAt != null ? existingPublishedAt : WorkspaceValidation.nowIso());
            }

            Map<String, Object> existingMetrics = item.get("metrics") instanceof Map<?, ?> m
                    ? (Map<String, Object>) m
                    : null;
            Map<String, Object> nextMetrics = WorkspaceValidation.buildMetricsSnapshot(entry, existingMetrics, sourceKind);

            String nextNoteFormat = nextMetrics.get("noteFormat") instanceof String s && !s.isEmpty()
                    ? s
                    : (item.get("noteFormat") instanceof String s ? s : null);

            String nextPublishedTitle = item.get("publishedTitle") instanceof String s ? s : null;
            if (Boolean.TRUE.equals(entry.get("bindPublishedTitle")) && entry.get("title") instanceof String) {
                String boundTitle = WorkspaceValidation.optionalText(entry.get("title"), "笔记标题", 200);
                if (!boundTitle.isEmpty() && !boundTitle.equals(title)) {
                    nextPublishedTitle = boundTitle;
                }
            }

            workspaceRepository.updateItemAfterMetricsImport(
                    userId,
                    itemId,
                    nextStatus,
                    nextPublishedUrl,
                    nextPublishedAtIso == null ? null : Instant.parse(nextPublishedAtIso),
                    nextPublishedTitle,
                    nextNoteFormat,
                    nextMetrics
            );
        }

        for (Object obj : externalList) {
            if (!(obj instanceof Map<?, ?> rawMap)) {
                throw ApiException.badRequest("外部记录条目格式无效。");
            }
            Map<String, Object> entry = (Map<String, Object>) rawMap;
            String title = WorkspaceValidation.requireText(entry.get("title"), "笔记标题", 200);
            String publishedAtIso = WorkspaceValidation.optionalIsoDate(entry.get("publishedAt"), "首次发布时间");
            Instant publishedAt = publishedAtIso != null ? Instant.parse(publishedAtIso) : Instant.now();

            String noteFormatClean = WorkspaceValidation.optionalText(entry.get("noteFormat"), "体裁", 30);
            String noteFormat = noteFormatClean.isEmpty() ? null : noteFormatClean;

            Map<String, Object> metricInput = new LinkedHashMap<>(entry);
            metricInput.put("noteFormat", noteFormatClean);
            Map<String, Object> metrics = WorkspaceValidation.buildMetricsSnapshot(metricInput, null, sourceKind);

            workspaceRepository.insertExternalPublishedItem(
                    userId,
                    UUID.randomUUID().toString(),
                    title,
                    noteFormat,
                    publishedAt,
                    metrics
            );
        }

        List<String> parts = new ArrayList<>();
        if (!updatesList.isEmpty()) {
            parts.add("更新 " + updatesList.size() + " 条已有已发布笔记");
        }
        if (!externalList.isEmpty()) {
            parts.add("新增 " + externalList.size() + " 条外部历史发布记录");
        }
        workspaceRepository.appendEvent(
                userId,
                "metrics_import",
                "已批量导入小红书数据（" + String.join("，", parts) + "；累计快照按自然日覆盖，不重复累加）。"
        );
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> createDiagnosis(long userId, Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求内容必须是一个对象。");
        }
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Set<String> sourcesSet = new HashSet<>();
        for (Map<String, Object> s : workspaceRepository.listSources(userId)) {
            sourcesSet.add(String.valueOf(s.get("id")));
        }
        Map<String, Object> record = WorkspaceValidation.buildDiagnosisRecord(body, sourcesSet);
        workspaceRepository.insertDiagnosisAndPrune(userId, record);
        workspaceRepository.appendEvent(
                userId,
                "diagnose",
                "已完成 AI 诊断（基于 " + record.get("measuredCount") + " 篇已发布数据），结果已保留在最近记录中。"
        );
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> deleteDiagnosis(long userId, String diagnosisId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        workspaceRepository.findDiagnosis(userId, diagnosisId)
                .orElseThrow(() -> ApiException.notFound("找不到这条诊断记录。"));
        workspaceRepository.deleteDiagnosis(userId, diagnosisId);
        workspaceRepository.appendEvent(userId, "diagnose", "已删除一条历史 AI 诊断记录。");
        return workspaceRepository.loadState(userId);
    }

    @SuppressWarnings("unchecked")
    private static void validateApprovedReviewForPublish(Map<String, Object> item, String title) {
        Object reviewObj = item.get("review");
        int revision = item.get("revision") instanceof Number n ? n.intValue() : -1;
        if (!(reviewObj instanceof Map<?, ?> review)) {
            throw ApiException.badRequest("「" + title + "」的审核已失效或存在阻断项，请重新检查确认后再导入。");
        }
        int reviewRev = review.get("revision") instanceof Number n ? n.intValue() : -2;
        if (reviewRev != revision) {
            throw ApiException.badRequest("「" + title + "」的审核已失效或存在阻断项，请重新检查确认后再导入。");
        }
        if (review.get("checks") instanceof List<?> checks) {
            for (Object c : checks) {
                if (c instanceof Map<?, ?> cm && "blocker".equals(cm.get("level"))) {
                    throw ApiException.badRequest("「" + title + "」的审核已失效或存在阻断项，请重新检查确认后再导入。");
                }
            }
        }
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> buildReport(List<Map<String, Object>> items) {
        List<Map<String, Object>> published = new ArrayList<>();
        for (Map<String, Object> item : items) {
            if ("published".equals(item.get("status"))) {
                published.add(item);
            }
        }

        List<Map<String, Object>> rows = new ArrayList<>();
        long totalViews = 0;
        long totalLikes = 0;
        long totalComments = 0;
        long totalSaves = 0;

        long impressions = 0;
        int impressionsCount = 0;
        double ctrSum = 0.0;
        int ctrMeasuredCount = 0;
        long shares = 0;
        long newFollowers = 0;
        long danmaku = 0;
        long watchSum = 0;
        int watchMeasuredCount = 0;

        for (Map<String, Object> item : published) {
            if (!(item.get("metrics") instanceof Map<?, ?> rawM)) {
                continue;
            }
            Map<String, Object> m = (Map<String, Object>) rawM;
            long views = asLong(m.get("views"));
            long likes = asLong(m.get("likes"));
            long comments = asLong(m.get("comments"));
            long saves = asLong(m.get("saves"));
            long interactions = likes + comments + saves;
            Double rate = views > 0 ? ((double) interactions / (double) views) : null;

            Long rowImpressions = asNullableLong(m.get("impressions"));
            Double rowCoverCtr = asNullableDouble(m.get("coverCtr"));
            Long rowShares = asNullableLong(m.get("shares"));
            Long rowNewFollowers = asNullableLong(m.get("newFollowers"));
            Long rowAvgWatchSeconds = asNullableLong(m.get("avgWatchSeconds"));
            Long rowDanmaku = asNullableLong(m.get("danmaku"));

            Object noteFormat = item.get("noteFormat") != null ? item.get("noteFormat") : m.get("noteFormat");
            int snapshotCount = (m.get("history") instanceof List<?> hist && !hist.isEmpty()) ? hist.size() : 1;

            Map<String, Object> row = new LinkedHashMap<>();
            row.put("id", item.get("id"));
            row.put("title", item.get("title"));
            row.put("publishedTitle", item.get("publishedTitle"));
            row.put("views", views);
            row.put("likes", likes);
            row.put("comments", comments);
            row.put("saves", saves);
            row.put("interactions", interactions);
            row.put("rate", rate);
            row.put("impressions", rowImpressions);
            row.put("coverCtr", rowCoverCtr);
            row.put("shares", rowShares);
            row.put("newFollowers", rowNewFollowers);
            row.put("avgWatchSeconds", rowAvgWatchSeconds);
            row.put("danmaku", rowDanmaku);
            row.put("noteFormat", noteFormat);
            row.put("externalRecord", Boolean.TRUE.equals(item.get("externalRecord")));
            row.put("source", m.get("source") instanceof String s && !s.isEmpty() ? s : "manual");
            row.put("publishedAt", item.get("publishedAt"));
            row.put("recordedAt", m.get("recordedAt"));
            row.put("snapshotCount", snapshotCount);
            rows.add(row);

            totalViews += views;
            totalLikes += likes;
            totalComments += comments;
            totalSaves += saves;

            if (rowImpressions != null) {
                impressions += rowImpressions;
                impressionsCount++;
            }
            if (rowCoverCtr != null) {
                ctrSum += rowCoverCtr;
                ctrMeasuredCount++;
            }
            if (rowShares != null) shares += rowShares;
            if (rowNewFollowers != null) newFollowers += rowNewFollowers;
            if (rowDanmaku != null) danmaku += rowDanmaku;
            if (rowAvgWatchSeconds != null) {
                watchSum += rowAvgWatchSeconds;
                watchMeasuredCount++;
            }
        }

        Map<String, Object> totals = new LinkedHashMap<>();
        totals.put("views", totalViews);
        totals.put("likes", totalLikes);
        totals.put("comments", totalComments);
        totals.put("saves", totalSaves);

        Double avgCoverCtr = ctrMeasuredCount > 0
                ? Math.round((ctrSum / ctrMeasuredCount) * 1_000_000.0) / 1_000_000.0
                : null;
        Long avgWatchSeconds = watchMeasuredCount > 0
                ? Math.round((double) watchSum / watchMeasuredCount)
                : null;

        Map<String, Object> funnelTotals = new LinkedHashMap<>();
        funnelTotals.put("impressions", impressions);
        funnelTotals.put("impressionsCount", impressionsCount);
        funnelTotals.put("avgCoverCtr", avgCoverCtr);
        funnelTotals.put("ctrMeasuredCount", ctrMeasuredCount);
        funnelTotals.put("shares", shares);
        funnelTotals.put("newFollowers", newFollowers);
        funnelTotals.put("danmaku", danmaku);
        funnelTotals.put("avgWatchSeconds", avgWatchSeconds);
        funnelTotals.put("watchMeasuredCount", watchMeasuredCount);

        Map<String, Object> bestRow = rows.stream()
                .filter(r -> asLong(r.get("views")) > 0)
                .sorted((a, b) -> {
                    int rateCmp = Double.compare(asNullableDouble(b.get("rate")), asNullableDouble(a.get("rate")));
                    if (rateCmp != 0) {
                        return rateCmp;
                    }
                    return Long.compare(asLong(b.get("views")), asLong(a.get("views")));
                })
                .findFirst()
                .orElse(null);

        List<String> recommendations = new ArrayList<>();
        if (rows.isEmpty()) {
            recommendations.add("尚未录入已发布内容的数据。先手动发布并登记，再录入同一观察周期的数据；不要用虚构数字代替真实实验。");
        } else {
            if (rows.size() < 5) {
                recommendations.add("目前只有 " + rows.size() + " 条内容数据，样本不足，不能据此断言某种选题更有效。");
            }
            if (bestRow != null) {
                recommendations.add("在已录入内容中，「" + bestRow.get("title") + "」的互动次数/浏览量比率最高。建议检查它的选题与表达差异，再用新内容验证，不能推断因果。");
            }
            if (rows.stream().anyMatch(r -> asLong(r.get("views")) == 0 && asLong(r.get("interactions")) > 0)) {
                recommendations.add("存在浏览量为 0、互动量却大于 0 的记录，请检查统计口径或录入数值；这类记录不计算互动率。");
            }
            if (rows.stream().anyMatch(r -> r.get("rate") instanceof Number n && n.doubleValue() > 1.0)) {
                recommendations.add("部分互动率超过 100%。同一人可多次互动，此指标不是独立用户占比；也请检查录入口径。");
            }
            if (bestRow == null) {
                recommendations.add("当前浏览量均为 0，无法计算互动率，请等待有效数据。");
            }
            if (impressionsCount > 0 && avgCoverCtr != null) {
                String pct = String.format(Locale.ROOT, "%.1f", avgCoverCtr * 100.0);
                recommendations.add("已记录 " + impressionsCount + " 条曝光与 " + ctrMeasuredCount + " 条封面点击率（平均 " + pct + "%），可结合下方 AI 漏斗诊断定位曝光或点击环节瓶颈。");
            }
        }
        recommendations.add("请比较发布后相同时间长度的数据。这里是本地统计与规则提示，不是 AI 分析；不代表平台实时数据，也不能保证涨粉。");

        Map<String, Object> best = null;
        if (bestRow != null) {
            best = new LinkedHashMap<>();
            best.put("id", bestRow.get("id"));
            best.put("title", bestRow.get("title"));
            best.put("views", bestRow.get("views"));
            best.put("interactions", bestRow.get("interactions"));
            best.put("rate", bestRow.get("rate"));
        }

        Map<String, Object> report = new LinkedHashMap<>();
        report.put("publishedCount", published.size());
        report.put("measuredCount", rows.size());
        report.put("totals", totals);
        report.put("funnelTotals", funnelTotals);
        report.put("interactionRate", totalViews > 0 ? ((double) (totalLikes + totalComments + totalSaves) / (double) totalViews) : null);
        report.put("best", best);
        report.put("recommendations", recommendations);
        report.put("rows", rows);
        return report;
    }

    private static long asLong(Object value) {
        return value instanceof Number n ? n.longValue() : 0L;
    }

    private static Long asNullableLong(Object value) {
        return value instanceof Number n ? n.longValue() : null;
    }

    private static Double asNullableDouble(Object value) {
        return value instanceof Number n ? n.doubleValue() : null;
    }
}
