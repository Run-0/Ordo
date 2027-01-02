package com.ordo.modules.item.service;

import com.ordo.common.ApiException;
import com.ordo.modules.item.entity.ItemEntity;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.http.HttpStatus;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Package-private collaborator for manual review gate, human approval, publish registration, metrics, and archival.
 * Always invoked through {@link ItemService} transactional boundaries.
 */
final class ItemReviewAndPublishDelegate {

    private final WorkspaceRepository workspaceRepository;
    private final ItemServiceSupport support;
    private final ItemLocalReviewChecker reviewChecker;

    ItemReviewAndPublishDelegate(
            WorkspaceRepository workspaceRepository,
            ItemServiceSupport support,
            ItemLocalReviewChecker reviewChecker
    ) {
        this.workspaceRepository = workspaceRepository;
        this.support = support;
        this.reviewChecker = reviewChecker;
    }

    Map<String, Object> reviewItem(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        for (String key : input.keySet()) {
            if (!"aiVerify".equals(key)) {
                throw ApiException.badRequest("检查请求参数无效。");
            }
        }
        boolean aiVerify = false;
        if (input.containsKey("aiVerify") && input.get("aiVerify") != null) {
            if (!(input.get("aiVerify") instanceof Boolean b)) {
                throw ApiException.badRequest("aiVerify 参数必须是布尔值。");
            }
            aiVerify = b;
        }

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不可重新审核。");
        }

        Map<String, Object> profile = workspaceRepository.loadProfile(userId);
        List<Map<String, Object>> sources = workspaceRepository.listSources(userId);
        List<String> boundSourceIds = workspaceRepository.listItemSourceIds(userId, itemId);
        Map<String, Object> aiMeta = support.readJsonMap(item.getAiJson());

        List<Map<String, Object>> checks = reviewChecker.runLocalReviewChecks(
                item.getTitle(),
                item.getBody(),
                boundSourceIds,
                sources,
                profile,
                aiMeta
        );

        boolean hasBlocker = checks.stream().anyMatch(c -> "blocker".equals(c.get("level")));
        if (aiVerify) {
            if (hasBlocker) {
                checks.add(ItemLocalReviewChecker.check("warning", "由于存在待修复的本地阻断项，本次未发起 AI 对照核查（未产生费用）。"));
            } else {
                throw new ApiException(
                        HttpStatus.NOT_IMPLEMENTED,
                        "AI 对照核查将在 Step 7 接入 Python Agent 后启用，当前请使用本地规则检查。"
                );
            }
        }

        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        Map<String, Object> review = new LinkedHashMap<>();
        review.put("revision", currentRev);
        review.put("checks", checks);
        review.put("createdAt", WorkspaceValidation.nowIso());

        int updated = workspaceRepository.updateItemReview(userId, itemId, currentRev, review);
        if (updated == 0) {
            throw ApiException.conflict("检查期间内容已被修改，请刷新后重新运行检查。");
        }

        long blockerCount = checks.stream().filter(c -> "blocker".equals(c.get("level"))).count();
        workspaceRepository.appendEvent(
                userId,
                "review",
                "「" + item.getTitle() + "」完成本地规则检查：" + blockerCount + " 个待修复项。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> approveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        Map<String, Object> review = support.readJsonMap(item.getReviewJson());
        int reviewRev = review != null && review.get("revision") instanceof Number n ? n.intValue() : -1;
        if (!"reviewed".equals(item.getStatus()) || review == null || reviewRev != currentRev) {
            throw ApiException.badRequest("请先对当前版本运行内容检查。");
        }
        if (review.get("checks") instanceof List<?> checks) {
            for (Object c : checks) {
                if (c instanceof Map<?, ?> cm && "blocker".equals(cm.get("level"))) {
                    throw ApiException.badRequest("请先修复检查中的待修复项，再重新检查。");
                }
            }
        }

        int updated = workspaceRepository.updateItemStatusAtRevision(userId, itemId, currentRev, "reviewed", "approved");
        if (updated == 0) {
            throw ApiException.conflict("内容状态或版本已变化，请刷新后重新确认。");
        }

        workspaceRepository.appendEvent(
                userId,
                "approve",
                "用户已人工确认「" + item.getTitle() + "」第 " + currentRev + " 版，尚未发布到平台。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> publishItem(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        if (!"approved".equals(item.getStatus())) {
            throw ApiException.badRequest("请先完成检查并人工确认当前版本。");
        }
        // Defense-in-depth hard gate check before publish
        Map<String, Object> review = support.readJsonMap(item.getReviewJson());
        int reviewRev = review != null && review.get("revision") instanceof Number n ? n.intValue() : -1;
        if (review == null || reviewRev != currentRev) {
            throw ApiException.badRequest("当前版本的审核已失效，请重新检查并人工确认后再发布。");
        }
        if (review.get("checks") instanceof List<?> checks) {
            for (Object c : checks) {
                if (c instanceof Map<?, ?> cm && "blocker".equals(cm.get("level"))) {
                    throw ApiException.badRequest("存在未修复的阻断项，不可发布。");
                }
            }
        }

        String rawPubTitle = input.containsKey("publishedTitle") && input.get("publishedTitle") != null
                ? WorkspaceValidation.text(input.get("publishedTitle"), "实际发布标题", 200, false)
                : "";
        String publishedTitle = (!rawPubTitle.isEmpty() && !rawPubTitle.equals(item.getTitle())) ? rawPubTitle : null;

        int updated = workspaceRepository.markItemPublished(userId, itemId, currentRev, publishedTitle, Instant.now());
        if (updated == 0) {
            throw ApiException.conflict("内容状态已变化，请刷新后再试。");
        }

        String displayTitle = publishedTitle != null ? publishedTitle : item.getTitle();
        workspaceRepository.appendEvent(
                userId,
                "publish",
                "已标记「" + displayTitle + "」为已发布；系统没有向平台发送内容。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> updatePublishedTitle(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if (!"published".equals(item.getStatus())) {
            throw ApiException.badRequest("仅已发布记录支持设置平台实际发布标题。");
        }

        String nextPubTitle = WorkspaceValidation.text(
                input.get("publishedTitle") == null ? "" : input.get("publishedTitle"),
                "平台实际发布标题",
                200,
                false
        );
        String resolved = (!nextPubTitle.isEmpty() && !nextPubTitle.equals(item.getTitle())) ? nextPubTitle : null;
        workspaceRepository.updateItemPublishedTitle(userId, itemId, resolved);

        workspaceRepository.appendEvent(
                userId,
                "publish",
                "已更新「" + item.getTitle() + "」的平台发布标题别名"
                        + (resolved != null ? "为「" + resolved + "」" : "（恢复与原草稿一致）") + "。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> saveMetrics(long userId, String itemId, Map<String, Object> body) {
        ItemServiceSupport.requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if (!"published".equals(item.getStatus())) {
            throw ApiException.badRequest("请先登记发布，再录入表现数据。");
        }

        Map<String, Object> existingMetrics = support.readJsonMap(item.getMetricsJson());
        Map<String, Object> nextMetrics = WorkspaceValidation.buildMetricsSnapshot(body, existingMetrics, "manual");
        String noteFormat = nextMetrics.get("noteFormat") instanceof String s && !s.isEmpty()
                ? s
                : item.getNoteFormat();

        workspaceRepository.updateItemMetrics(userId, itemId, nextMetrics, noteFormat);
        workspaceRepository.appendEvent(
                userId,
                "metrics",
                "已保存「" + item.getTitle() + "」的手动录入数据（累计快照，覆盖上一次数值，不重复累加）。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> archiveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容已归入发布历史，无需重复归档。");
        }
        workspaceRepository.updateItemArchived(userId, itemId, true);
        workspaceRepository.appendEvent(userId, "archive", "已将「" + item.getTitle() + "」移入归档。");
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> unarchiveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        workspaceRepository.updateItemArchived(userId, itemId, false);
        workspaceRepository.appendEvent(userId, "unarchive", "已将「" + item.getTitle() + "」移回活跃任务列表。");
        return workspaceRepository.loadState(userId);
    }
}
