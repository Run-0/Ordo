package com.ordo.modules.item.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.modules.item.entity.ItemEntity;
import com.ordo.modules.item.mapper.ItemMapper;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Package-private collaborator for planning, manual edits, AI draft/refine persistence, source bindings, and version restoration.
 * Always invoked through {@link ItemService} transactional boundaries.
 */
final class ItemPlanningAndDraftDelegate {

    private static final Set<String> ALLOWED_VERSION_SOURCES = Set.of("manual", "ai-draft", "ai-refine");

    private static final List<TemplateIdea> TEMPLATE_IDEAS = List.of(
            new TemplateIdea(
                    "待办越写越多？试试先分成这三类",
                    "用一个具体的一周任务例子，讲清分类方法。",
                    "问题明确，可用自己的任务清单拍图验证，不依赖付费工具。"
            ),
            new TemplateIdea(
                    "一份能照着做的周末复盘清单",
                    "围绕完成、卡住、下周调整三个问题展开。",
                    "适合图文清单，也方便后续用自己的实践补充证据。"
            ),
            new TemplateIdea(
                    "任务清单为什么写了却没开始？",
                    "把模糊目标改写成能立刻执行的下一步动作。",
                    "切口小，能用修改前后的任务描述进行对照。"
            ),
            new TemplateIdea(
                    "用一页纸规划明天：先留出缓冲时间",
                    "展示一页计划如何容纳必要任务与意外事项。",
                    "制作成本低，不需要引用无法核实的产品功能。"
            ),
            new TemplateIdea(
                    "别急着换工具，先记录你卡在哪一步",
                    "从个人工作流程找问题，再决定是否需要新工具。",
                    "避免空泛推荐，鼓励真实记录而不是夸大效率收益。"
            )
    );

    private record TemplateIdea(String title, String angle, String reason) {}

    private final ItemMapper itemMapper;
    private final WorkspaceRepository workspaceRepository;
    private final ObjectMapper objectMapper;
    private final ItemServiceSupport support;

    ItemPlanningAndDraftDelegate(
            ItemMapper itemMapper,
            WorkspaceRepository workspaceRepository,
            ObjectMapper objectMapper,
            ItemServiceSupport support
    ) {
        this.itemMapper = itemMapper;
        this.workspaceRepository = workspaceRepository;
        this.objectMapper = objectMapper;
        this.support = support;
    }

    Map<String, Object> plan(long userId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        List<Map<String, Object>> existingItems = workspaceRepository.listItems(userId);
        Set<String> existingTitles = new HashSet<>();
        for (Map<String, Object> existing : existingItems) {
            if (existing.get("title") instanceof String t) {
                existingTitles.add(t);
            }
        }

        if (input.get("items") instanceof List<?> rawItems) {
            if (rawItems.isEmpty() || rawItems.size() > 5) {
                throw ApiException.badRequest("一次最多采纳 1 到 5 个选题。");
            }
            Set<String> sourcesSet = new HashSet<>();
            for (Map<String, Object> s : workspaceRepository.listSources(userId)) {
                sourcesSet.add(String.valueOf(s.get("id")));
            }

            List<ItemEntity> candidates = new ArrayList<>();
            List<List<String>> candidateSourceIds = new ArrayList<>();
            OffsetDateTime baseNow = OffsetDateTime.now(ZoneOffset.UTC);

            for (int i = 0; i < rawItems.size(); i++) {
                if (!(rawItems.get(i) instanceof Map<?, ?> rawMap)) {
                    throw ApiException.badRequest("第 " + (i + 1) + " 个选题格式无效。");
                }
                Map<String, Object> entry = ItemServiceSupport.toStringKeyMap(rawMap);
                String title = WorkspaceValidation.requireText(entry.get("title"), "第 " + (i + 1) + " 个选题标题", 200);
                if (!existingTitles.add(title)) {
                    throw ApiException.badRequest("选题「" + title + "」已存在，请勿重复添加。");
                }
                String angle = WorkspaceValidation.requireText(entry.get("angle"), "选题「" + title + "」的内容角度", 2000);
                String reason = WorkspaceValidation.requireText(entry.get("reason"), "选题「" + title + "」的规划理由", 2000);
                Object estObj = entry.get("estimatedMinutes") != null ? entry.get("estimatedMinutes") : 40;
                int estimatedMinutes = WorkspaceValidation.requireInt(estObj, "选题「" + title + "」预估用时", 20, 180);

                Set<String> dedupSources = new LinkedHashSet<>();
                if (entry.get("sourceIds") instanceof List<?> rawSids) {
                    for (Object sidObj : rawSids) {
                        if (!(sidObj instanceof String sid) || !sourcesSet.contains(sid)) {
                            throw ApiException.badRequest("选题「" + title + "」引用的资料不存在。");
                        }
                        dedupSources.add(sid);
                    }
                }

                OffsetDateTime ts = baseNow.plusNanos(i * 1_000_000L);
                candidates.add(ItemServiceSupport.newIdeaEntity(userId, title, angle, reason, estimatedMinutes, ts));
                candidateSourceIds.add(new ArrayList<>(dedupSources));
            }

            if (existingItems.size() + candidates.size() > WorkspaceValidation.MAX_ITEMS) {
                throw ApiException.badRequest("当前工作台最多保留 " + WorkspaceValidation.MAX_ITEMS + " 条内容，请先导出备份或清理历史。");
            }
            for (int i = 0; i < candidates.size(); i++) {
                ItemEntity entity = candidates.get(i);
                itemMapper.insert(entity);
                if (!candidateSourceIds.get(i).isEmpty()) {
                    workspaceRepository.replaceItemSources(userId, entity.getId(), candidateSourceIds.get(i));
                }
            }
            workspaceRepository.appendEvent(userId, "plan", "已采纳 " + candidates.size() + " 个规划选题。");
            return workspaceRepository.loadState(userId);
        }

        Object countObj = input.get("count") != null ? input.get("count") : 3;
        int count = WorkspaceValidation.requireInt(countObj, "选题数量", 1, 5);
        if (existingItems.size() + count > WorkspaceValidation.MAX_ITEMS) {
            throw ApiException.badRequest("当前工作台最多保留 " + WorkspaceValidation.MAX_ITEMS + " 条内容，请先导出备份或清理历史。");
        }

        List<TemplateIdea> available = new ArrayList<>();
        for (TemplateIdea idea : TEMPLATE_IDEAS) {
            if (!existingTitles.contains(idea.title())) {
                available.add(idea);
            }
        }
        if (available.size() < count) {
            throw ApiException.badRequest("内置模板只剩 " + available.size() + " 个未使用选题，请减少数量。更多选题需要后续接入 AI。");
        }

        OffsetDateTime baseNow = OffsetDateTime.now(ZoneOffset.UTC);
        for (int i = 0; i < count; i++) {
            TemplateIdea idea = available.get(i);
            OffsetDateTime ts = baseNow.plusNanos(i * 1_000_000L);
            itemMapper.insert(ItemServiceSupport.newIdeaEntity(userId, idea.title(), idea.angle(), idea.reason(), 40, ts));
        }
        workspaceRepository.appendEvent(userId, "plan", "用内置模板创建了 " + count + " 个选题。");
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> editItem(long userId, String itemId, Map<String, Object> body) {
        ItemServiceSupport.requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能编辑，请保留发布时版本。");
        }
        if (!body.containsKey("title") && !body.containsKey("body")) {
            throw ApiException.badRequest("没有提交需要修改的内容。");
        }

        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        ItemServiceSupport.checkExpectedRevision(
                body,
                currentRev,
                "这条内容已在其他页面被修改（服务器当前为第 " + currentRev + " 版）。本次保存未生效，请刷新查看最新版本后合并你的修改，避免覆盖。"
        );

        String versionSource = body.get("versionSource") instanceof String vs && ALLOWED_VERSION_SOURCES.contains(vs)
                ? vs
                : "manual";
        String versionNote = body.get("versionNote") instanceof String vn
                ? ItemServiceSupport.sliceUtf16(vn.trim(), 160)
                : "";

        String nextTitle = body.containsKey("title")
                ? WorkspaceValidation.requireText(body.get("title"), "标题", 200)
                : item.getTitle();
        String nextBody = body.containsKey("body")
                ? WorkspaceValidation.text(body.get("body"), "正文", 20000, false)
                : item.getBody();

        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        ItemServiceSupport.VersionHistoryUpdate history = ItemServiceSupport.recordSnapshotIfChanged(
                support.readJsonList(item.getVersionsJson()),
                currentRev,
                oldTitle,
                oldBody,
                nextTitle,
                nextBody,
                versionSource,
                versionNote
        );

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(history.versions() == null ? null : support.writeJson(history.versions()));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        int nextRev = currentRev + 1;
        support.updateWithOptimisticLockOrThrow(
                userId,
                item,
                "这条内容已在其他页面被修改，本次保存未生效，请刷新查看最新版本后合并你的修改，避免覆盖。"
        );

        workspaceRepository.appendEvent(userId, "edit", "「" + nextTitle + "」保存为第 " + nextRev + " 版，需重新检查与确认。");
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> applyAiDraftResult(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            Map<String, Object> draftResult,
            String providerLabel,
            String model
    ) {
        String conflictMsg = "生成期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。";
        ItemEntity item = loadItemMatchingAiSnapshotOrConflict(
                userId, itemId, originalRevision, originalSourcesJson, originalProfileJson, conflictMsg
        );
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        String nextTitle = WorkspaceValidation.requireText(draftResult.get("title"), "标题", 200);
        String nextBody = WorkspaceValidation.text(draftResult.get("body"), "正文", 20000, false);

        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        ItemServiceSupport.VersionHistoryUpdate history = ItemServiceSupport.recordSnapshotIfChanged(
                support.readJsonList(item.getVersionsJson()),
                currentRev,
                oldTitle,
                oldBody,
                nextTitle,
                nextBody,
                "ai-draft",
                "AI 重新起草前自动保留"
        );

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(history.versions() == null ? null : support.writeJson(history.versions()));
        if (draftResult.get("ai") instanceof Map<?, ?> aiMap) {
            item.setAiJson(support.writeJson(aiMap));
        }
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        support.updateWithOptimisticLockOrThrow(userId, item, conflictMsg);

        if (draftResult.get("sourceIds") instanceof List<?> rawSourceIds) {
            Set<String> existingSourceIds = new HashSet<>();
            for (Map<String, Object> s : workspaceRepository.listSources(userId)) {
                existingSourceIds.add(String.valueOf(s.get("id")));
            }
            Set<String> validIds = new LinkedHashSet<>();
            for (Object sidObj : rawSourceIds) {
                if (sidObj instanceof String sid && existingSourceIds.contains(sid)) {
                    validIds.add(sid);
                }
            }
            workspaceRepository.replaceItemSources(userId, itemId, new ArrayList<>(validIds));
        }

        workspaceRepository.appendEvent(
                userId,
                "ai-draft",
                "「" + nextTitle + "」已通过「" + providerLabel + " · " + model + "」与本机资料读取工具起草，尚待人工核实，未发布。"
        );
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> applyAiRefineResult(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            String instruction,
            Map<String, Object> refineResult,
            String providerLabel,
            String model
    ) {
        String conflictMsg = "微调期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。";
        ItemEntity item = loadItemMatchingAiSnapshotOrConflict(
                userId, itemId, originalRevision, originalSourcesJson, originalProfileJson, conflictMsg
        );
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        String nextTitle = WorkspaceValidation.requireText(refineResult.get("title"), "标题", 200);
        String nextBody = WorkspaceValidation.text(refineResult.get("body"), "正文", 20000, false);
        String changeSummary = refineResult.get("changeSummary") instanceof String cs ? cs.trim() : "已按指令完成微调。";
        String mode = "selection".equals(refineResult.get("mode")) ? "selection" : "full";

        String cleanInst = ItemServiceSupport.sliceUtf16(instruction == null ? "" : instruction.trim(), 36);
        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        ItemServiceSupport.VersionHistoryUpdate history = ItemServiceSupport.recordSnapshotIfChanged(
                support.readJsonList(item.getVersionsJson()),
                currentRev,
                oldTitle,
                oldBody,
                nextTitle,
                nextBody,
                "ai-refine",
                "微调前（指令：" + cleanInst + "）"
        );

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(history.versions() == null ? null : support.writeJson(history.versions()));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        support.updateWithOptimisticLockOrThrow(userId, item, conflictMsg);

        workspaceRepository.appendEvent(
                userId,
                "ai-refine",
                "「" + nextTitle + "」已按指令完成 AI 局部微调（" + providerLabel + " · " + model + "）：" + changeSummary
        );

        Map<String, Object> updatedState = workspaceRepository.loadState(userId);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("state", updatedState);
        out.put("changeSummary", changeSummary);
        out.put("mode", mode);
        out.put("undoVersionId", history.latestVersionId());
        return out;
    }

    Map<String, Object> deleteItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容已计入发布历史与数据复盘，不能直接删除。");
        }
        support.deleteItemEntity(userId, itemId);
        workspaceRepository.appendEvent(userId, "item_delete", "已删除选题「" + item.getTitle() + "」。");
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> updateItemSources(long userId, String itemId, Map<String, Object> body) {
        ItemServiceSupport.requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能更改绑定资料，请保留发布时记录。");
        }
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        ItemServiceSupport.checkExpectedRevision(
                body,
                currentRev,
                "这条内容已在其他页面被修改（服务器当前为第 " + currentRev + " 版），请刷新后再更换参考资料。"
        );

        if (!(body.get("sourceIds") instanceof List<?> rawIds) || rawIds.size() > 10) {
            throw ApiException.badRequest("绑定资料列表无效（最多关联 10 份）。");
        }
        Set<String> sourcesSet = new HashSet<>();
        for (Map<String, Object> s : workspaceRepository.listSources(userId)) {
            sourcesSet.add(String.valueOf(s.get("id")));
        }
        Set<String> deduped = new LinkedHashSet<>();
        for (Object sidObj : rawIds) {
            if (!(sidObj instanceof String sid) || !sourcesSet.contains(sid)) {
                throw ApiException.badRequest("绑定的参考资料不存在。");
            }
            deduped.add(sid);
        }
        List<String> nextSourceIds = new ArrayList<>(deduped);

        if ("reviewed".equals(item.getStatus()) || "approved".equals(item.getStatus())) {
            item.setReviewJson(null);
            String bodyStr = item.getBody() == null ? "" : item.getBody();
            item.setStatus(bodyStr.trim().isEmpty() ? "idea" : "draft");
        }
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        support.updateWithOptimisticLockOrThrow(
                userId,
                item,
                "这条内容已在其他页面被修改，请刷新后再更换参考资料。"
        );
        workspaceRepository.replaceItemSources(userId, itemId, nextSourceIds);

        workspaceRepository.appendEvent(userId, "edit", "「" + item.getTitle() + "」已更新绑定的参考资料（共 " + nextSourceIds.size() + " 份）。");
        return workspaceRepository.loadState(userId);
    }

    Map<String, Object> restoreVersion(long userId, String itemId, Map<String, Object> body) {
        ItemServiceSupport.requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = support.loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能恢复历史版本，请保留发布时版本。");
        }
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        ItemServiceSupport.checkExpectedRevision(
                body,
                currentRev,
                "这条内容已在其他页面被修改（服务器当前为第 " + currentRev + " 版），请刷新后再恢复版本。"
        );

        String versionId = WorkspaceValidation.requireText(body.get("versionId"), "历史版本编号", 100);
        List<Map<String, Object>> versions = support.readJsonList(item.getVersionsJson());
        Map<String, Object> target = null;
        if (versions != null) {
            for (Map<String, Object> v : versions) {
                if (versionId.equals(v.get("id"))) {
                    target = v;
                    break;
                }
            }
        }
        if (target == null) {
            throw ApiException.notFound("找不到指定的草稿历史版本。");
        }

        String targetTitle = String.valueOf(target.getOrDefault("title", ""));
        String targetBody = String.valueOf(target.getOrDefault("body", ""));
        int targetRev = target.get("revision") instanceof Number n ? n.intValue() : 0;

        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        ItemServiceSupport.VersionHistoryUpdate history = ItemServiceSupport.recordSnapshotIfChanged(
                versions,
                currentRev,
                oldTitle,
                oldBody,
                targetTitle,
                targetBody,
                "restore",
                "恢复到第 " + targetRev + " 版前自动保留"
        );

        item.setTitle(targetTitle);
        item.setBody(targetBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(support.writeJson(history.versions()));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        int nextRev = currentRev + 1;
        support.updateWithOptimisticLockOrThrow(
                userId,
                item,
                "这条内容已在其他页面被修改，请刷新后再恢复版本。"
        );

        workspaceRepository.appendEvent(
                userId,
                "restore",
                "已将「" + targetTitle + "」恢复至历史第 " + targetRev + " 版快照（当前升为第 " + nextRev + " 版，需重新检查与确认）。"
        );
        return workspaceRepository.loadState(userId);
    }

    private ItemEntity loadItemMatchingAiSnapshotOrConflict(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            String conflictMessage
    ) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> latestState = workspaceRepository.loadState(userId);
        ItemEntity item = support.findItemEntity(userId, itemId);
        int currentRev = item != null && item.getRevision() != null ? item.getRevision() : -1;
        if (item == null
                || currentRev != originalRevision
                || "published".equals(item.getStatus())
                || !ItemServiceSupport.sourcesFingerprint(latestState.get("sources"), objectMapper).equals(originalSourcesJson)
                || !support.writeJson(latestState.get("profile")).equals(originalProfileJson)) {
            throw ApiException.conflict(conflictMessage);
        }
        return item;
    }
}
