package com.ordo.modules.item.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.modules.item.entity.ItemEntity;
import com.ordo.modules.item.mapper.ItemMapper;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

@Service
public class ItemService {

    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private static final TypeReference<List<Map<String, Object>>> LIST_MAP_TYPE = new TypeReference<>() {};

    private static final Set<String> ALLOWED_VERSION_SOURCES = Set.of("manual", "ai-draft", "ai-refine");
    private static final Set<String> ALLOWED_STORYBOARD_KEYS = Set.of("mode", "aspectRatio");

    private static final Pattern PLACEHOLDER_RE = Pattern.compile("\\[待补充[：:]");
    private static final Pattern EXAGGERATED_RE = Pattern.compile("(100[%％]|保证|稳赚|全网第一|永久免费|完全免费|零风险)");
    private static final Pattern CONCISE_MODE_RE = Pattern.compile("极简|短卡|每日一题");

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
    private final LocalStoryboardService localStoryboardService;
    private final ObjectMapper objectMapper;

    public ItemService(
            ItemMapper itemMapper,
            WorkspaceRepository workspaceRepository,
            LocalStoryboardService localStoryboardService,
            ObjectMapper objectMapper
    ) {
        this.itemMapper = itemMapper;
        this.workspaceRepository = workspaceRepository;
        this.localStoryboardService = localStoryboardService;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> calculateTimeBudget(long userId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        return WorkspaceValidation.calculateTimeBudget(
                workspaceRepository.loadProfile(userId),
                workspaceRepository.listItems(userId)
        );
    }

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> plan(long userId, Map<String, Object> body) {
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
                Map<String, Object> entry = (Map<String, Object>) rawMap;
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
                candidates.add(newIdeaEntity(userId, title, angle, reason, estimatedMinutes, ts));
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
            itemMapper.insert(newIdeaEntity(userId, idea.title(), idea.angle(), idea.reason(), 40, ts));
        }
        workspaceRepository.appendEvent(userId, "plan", "用内置模板创建了 " + count + " 个选题。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> editItem(long userId, String itemId, Map<String, Object> body) {
        requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能编辑，请保留发布时版本。");
        }
        if (!body.containsKey("title") && !body.containsKey("body")) {
            throw ApiException.badRequest("没有提交需要修改的内容。");
        }

        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        checkExpectedRevision(
                body,
                currentRev,
                "这条内容已在其他页面被修改（服务器当前为第 " + currentRev + " 版）。本次保存未生效，请刷新查看最新版本后合并你的修改，避免覆盖。"
        );

        String versionSource = body.get("versionSource") instanceof String vs && ALLOWED_VERSION_SOURCES.contains(vs)
                ? vs
                : "manual";
        String versionNote = body.get("versionNote") instanceof String vn
                ? sliceUtf16(vn.trim(), 160)
                : "";

        String nextTitle = body.containsKey("title")
                ? WorkspaceValidation.requireText(body.get("title"), "标题", 200)
                : item.getTitle();
        String nextBody = body.containsKey("body")
                ? WorkspaceValidation.text(body.get("body"), "正文", 20000, false)
                : item.getBody();

        List<Map<String, Object>> versions = readJsonList(item.getVersionsJson());
        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        if (!oldBody.trim().isEmpty() && (!nextTitle.equals(oldTitle) || !nextBody.equals(oldBody))) {
            if (versions == null) {
                versions = new ArrayList<>();
            }
            Map<String, Object> newest = versions.isEmpty() ? null : versions.get(0);
            if (newest == null || !oldTitle.equals(newest.get("title")) || !oldBody.equals(newest.get("body"))) {
                versions.add(0, buildSnapshot(currentRev, oldTitle, oldBody, versionSource, versionNote));
                if (versions.size() > 10) {
                    versions = new ArrayList<>(versions.subList(0, 10));
                }
            }
        }

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(versions == null ? null : writeJson(versions));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        int nextRev = currentRev + 1;
        updateWithOptimisticLockOrThrow(
                userId,
                item,
                "这条内容已在其他页面被修改，本次保存未生效，请刷新查看最新版本后合并你的修改，避免覆盖。"
        );

        workspaceRepository.appendEvent(userId, "edit", "「" + nextTitle + "」保存为第 " + nextRev + " 版，需重新检查与确认。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> applyAiDraftResult(
            long userId,
            String itemId,
            int originalRevision,
            String originalSourcesJson,
            String originalProfileJson,
            Map<String, Object> draftResult,
            String providerLabel,
            String model
    ) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> latestState = workspaceRepository.loadState(userId);
        ItemEntity item = itemMapper.selectOne(byUserAndId(userId, itemId));
        int currentRev = item != null && item.getRevision() != null ? item.getRevision() : -1;
        if (item == null
                || currentRev != originalRevision
                || "published".equals(item.getStatus())
                || !sourcesFingerprint(latestState.get("sources"), objectMapper).equals(originalSourcesJson)
                || !writeJson(latestState.get("profile")).equals(originalProfileJson)) {
            throw ApiException.conflict("生成期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。");
        }

        String nextTitle = WorkspaceValidation.requireText(draftResult.get("title"), "标题", 200);
        String nextBody = WorkspaceValidation.text(draftResult.get("body"), "正文", 20000, false);

        List<Map<String, Object>> versions = readJsonList(item.getVersionsJson());
        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        if (!oldBody.trim().isEmpty() && (!nextTitle.equals(oldTitle) || !nextBody.equals(oldBody))) {
            if (versions == null) {
                versions = new ArrayList<>();
            }
            Map<String, Object> newest = versions.isEmpty() ? null : versions.get(0);
            if (newest == null || !oldTitle.equals(newest.get("title")) || !oldBody.equals(newest.get("body"))) {
                versions.add(0, buildSnapshot(currentRev, oldTitle, oldBody, "ai-draft", "AI 重新起草前自动保留"));
                if (versions.size() > 10) {
                    versions = new ArrayList<>(versions.subList(0, 10));
                }
            }
        }

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(versions == null ? null : writeJson(versions));
        if (draftResult.get("ai") instanceof Map<?, ?> aiMap) {
            item.setAiJson(writeJson(aiMap));
        }
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        updateWithOptimisticLockOrThrow(
                userId,
                item,
                "生成期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。"
        );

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

    @Transactional
    public Map<String, Object> applyAiRefineResult(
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
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> latestState = workspaceRepository.loadState(userId);
        ItemEntity item = itemMapper.selectOne(byUserAndId(userId, itemId));
        int currentRev = item != null && item.getRevision() != null ? item.getRevision() : -1;
        if (item == null
                || currentRev != originalRevision
                || "published".equals(item.getStatus())
                || !sourcesFingerprint(latestState.get("sources"), objectMapper).equals(originalSourcesJson)
                || !writeJson(latestState.get("profile")).equals(originalProfileJson)) {
            throw ApiException.conflict("微调期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。");
        }

        String nextTitle = WorkspaceValidation.requireText(refineResult.get("title"), "标题", 200);
        String nextBody = WorkspaceValidation.text(refineResult.get("body"), "正文", 20000, false);
        String changeSummary = refineResult.get("changeSummary") instanceof String cs ? cs.trim() : "已按指令完成微调。";
        String mode = "selection".equals(refineResult.get("mode")) ? "selection" : "full";

        String cleanInst = sliceUtf16(instruction == null ? "" : instruction.trim(), 36);
        List<Map<String, Object>> versions = readJsonList(item.getVersionsJson());
        String oldTitle = item.getTitle() == null ? "" : item.getTitle();
        String oldBody = item.getBody() == null ? "" : item.getBody();
        String undoVersionId = "";
        if (!oldBody.trim().isEmpty() && (!nextTitle.equals(oldTitle) || !nextBody.equals(oldBody))) {
            if (versions == null) {
                versions = new ArrayList<>();
            }
            Map<String, Object> newest = versions.isEmpty() ? null : versions.get(0);
            if (newest == null || !oldTitle.equals(newest.get("title")) || !oldBody.equals(newest.get("body"))) {
                Map<String, Object> snap = buildSnapshot(currentRev, oldTitle, oldBody, "ai-refine", "微调前（指令：" + cleanInst + "）");
                versions.add(0, snap);
                if (versions.size() > 10) {
                    versions = new ArrayList<>(versions.subList(0, 10));
                }
                undoVersionId = String.valueOf(snap.get("id"));
            } else {
                undoVersionId = String.valueOf(newest.getOrDefault("id", ""));
            }
        } else if (versions != null && !versions.isEmpty()) {
            undoVersionId = String.valueOf(versions.get(0).getOrDefault("id", ""));
        }

        item.setTitle(nextTitle);
        item.setBody(nextBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(versions == null ? null : writeJson(versions));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        updateWithOptimisticLockOrThrow(
                userId,
                item,
                "微调期间内容或资料已变化，为保护你的修改，未覆盖原稿；本次模型请求已发生。"
        );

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
        out.put("undoVersionId", undoVersionId);
        return out;
    }

    @Transactional
    public Map<String, Object> deleteItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容已计入发布历史与数据复盘，不能直接删除。");
        }
        itemMapper.delete(byUserAndId(userId, itemId));
        workspaceRepository.appendEvent(userId, "item_delete", "已删除选题「" + item.getTitle() + "」。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> updateItemSources(long userId, String itemId, Map<String, Object> body) {
        requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能更改绑定资料，请保留发布时记录。");
        }
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        checkExpectedRevision(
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

        updateWithOptimisticLockOrThrow(
                userId,
                item,
                "这条内容已在其他页面被修改，请刷新后再更换参考资料。"
        );
        workspaceRepository.replaceItemSources(userId, itemId, nextSourceIds);

        workspaceRepository.appendEvent(userId, "edit", "「" + item.getTitle() + "」已更新绑定的参考资料（共 " + nextSourceIds.size() + " 份）。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> restoreVersion(long userId, String itemId, Map<String, Object> body) {
        requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);

        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不能恢复历史版本，请保留发布时版本。");
        }
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();
        checkExpectedRevision(
                body,
                currentRev,
                "这条内容已在其他页面被修改（服务器当前为第 " + currentRev + " 版），请刷新后再恢复版本。"
        );

        String versionId = WorkspaceValidation.requireText(body.get("versionId"), "历史版本编号", 100);
        List<Map<String, Object>> versions = readJsonList(item.getVersionsJson());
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
        if (!oldBody.trim().isEmpty() && (!oldTitle.equals(targetTitle) || !oldBody.equals(targetBody))) {
            Map<String, Object> newest = versions.isEmpty() ? null : versions.get(0);
            if (newest == null || !oldTitle.equals(newest.get("title")) || !oldBody.equals(newest.get("body"))) {
                versions.add(0, buildSnapshot(
                        currentRev,
                        oldTitle,
                        oldBody,
                        "restore",
                        "恢复到第 " + targetRev + " 版前自动保留"
                ));
                if (versions.size() > 10) {
                    versions = new ArrayList<>(versions.subList(0, 10));
                }
            }
        }

        item.setTitle(targetTitle);
        item.setBody(targetBody);
        item.setReviewJson(null);
        item.setStatus("draft");
        item.setVersionsJson(writeJson(versions));
        item.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));

        int nextRev = currentRev + 1;
        updateWithOptimisticLockOrThrow(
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

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> reviewItem(long userId, String itemId, Map<String, Object> body) {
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
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容不可重新审核。");
        }

        Map<String, Object> profile = workspaceRepository.loadProfile(userId);
        List<Map<String, Object>> sources = workspaceRepository.listSources(userId);
        List<String> boundSourceIds = workspaceRepository.listItemSourceIds(userId, itemId);
        Map<String, Object> aiMeta = readJsonMap(item.getAiJson());

        List<Map<String, Object>> checks = runLocalReviewChecks(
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
                checks.add(check("warning", "由于存在待修复的本地阻断项，本次未发起 AI 对照核查（未产生费用）。"));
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

    @Transactional
    @SuppressWarnings("unchecked")
    public Map<String, Object> approveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        Map<String, Object> review = readJsonMap(item.getReviewJson());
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

    @Transactional
    public Map<String, Object> publishItem(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        int currentRev = item.getRevision() == null ? 0 : item.getRevision();

        if (!"approved".equals(item.getStatus())) {
            throw ApiException.badRequest("请先完成检查并人工确认当前版本。");
        }
        // Defense-in-depth hard gate check before publish
        Map<String, Object> review = readJsonMap(item.getReviewJson());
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

    @Transactional
    public Map<String, Object> updatePublishedTitle(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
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

    @Transactional
    public Map<String, Object> saveMetrics(long userId, String itemId, Map<String, Object> body) {
        requireObjectBody(body);
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if (!"published".equals(item.getStatus())) {
            throw ApiException.badRequest("请先登记发布，再录入表现数据。");
        }

        Map<String, Object> existingMetrics = readJsonMap(item.getMetricsJson());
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

    @Transactional
    public Map<String, Object> archiveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        if ("published".equals(item.getStatus())) {
            throw ApiException.badRequest("已发布内容已归入发布历史，无需重复归档。");
        }
        workspaceRepository.updateItemArchived(userId, itemId, true);
        workspaceRepository.appendEvent(userId, "archive", "已将「" + item.getTitle() + "」移入归档。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> unarchiveItem(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        workspaceRepository.updateItemArchived(userId, itemId, false);
        workspaceRepository.appendEvent(userId, "unarchive", "已将「" + item.getTitle() + "」移回活跃任务列表。");
        return workspaceRepository.loadState(userId);
    }

    @Transactional(readOnly = true)
    public Map<String, Object> videoStoryboard(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        for (String key : input.keySet()) {
            if (!ALLOWED_STORYBOARD_KEYS.contains(key)) {
                throw ApiException.badRequest("视频分镜请求参数无效。");
            }
        }
        String mode = "ai".equals(input.get("mode")) ? "ai" : "local";
        String aspectRatio = "16:9".equals(input.get("aspectRatio")) ? "16:9" : "9:16";

        ItemEntity item = loadItemEntityOrThrow(userId, itemId);
        String itemBody = item.getBody() == null ? "" : item.getBody();
        if (itemBody.trim().isEmpty()) {
            throw ApiException.badRequest("当前正文为空，请先写一点正文或 AI 起草后再生成视频分镜。");
        }

        if ("local".equals(mode)) {
            List<Map<String, Object>> scenes = localStoryboardService.buildLocalStoryboard(item.getTitle(), itemBody);
            Map<String, Object> res = new LinkedHashMap<>();
            res.put("mode", "local");
            res.put("aspectRatio", aspectRatio);
            res.put("scenes", scenes);
            return res;
        }

        throw new ApiException(
                HttpStatus.NOT_IMPLEMENTED,
                "AI 视频分镜将在 Step 7 接入 Python Agent 后启用，当前请使用免费本地拆镜。"
        );
    }

    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> runLocalReviewChecks(
            String rawTitle,
            String rawBody,
            List<String> boundSourceIds,
            List<Map<String, Object>> allSources,
            Map<String, Object> profile,
            Map<String, Object> aiMeta
    ) {
        String title = rawTitle == null ? "" : rawTitle;
        String body = rawBody == null ? "" : rawBody;
        List<String> sourceIds = boundSourceIds == null ? List.of() : boundSourceIds;
        List<Map<String, Object>> sources = allSources == null ? List.of() : allSources;

        List<Map<String, Object>> checks = new ArrayList<>();
        if (title.trim().isEmpty() || body.trim().isEmpty()) {
            checks.add(check("blocker", "标题和正文不能为空。"));
        }
        if (PLACEHOLDER_RE.matcher(body).find()) {
            checks.add(check("blocker", "正文仍有“[待补充：…]”占位内容，请写成真实内容后再确认。"));
        }
        if (!body.isEmpty() && body.length() < 80) {
            checks.add(check("warning", "正文较短，请确认是否讲清问题、步骤和适用范围。"));
        }
        if (EXAGGERATED_RE.matcher(title + "\n" + body).find()) {
            checks.add(check("warning", "发现可能夸大或需证据支持的用语，请逐一核实。这不是平台完整合规检测。"));
        }
        if (sourceIds.isEmpty()) {
            checks.add(check("warning", "没有关联参考资料，请自行核实事实依据。"));
        }

        Map<String, Map<String, Object>> sourceById = new LinkedHashMap<>();
        for (Map<String, Object> s : sources) {
            sourceById.put(String.valueOf(s.get("id")), s);
        }
        boolean usesBuiltin = sourceIds.stream()
                .map(sourceById::get)
                .anyMatch(s -> s != null && "builtin".equals(s.get("kind")));
        if (usesBuiltin) {
            checks.add(check("warning", "引用了内置演示资料，不是外部权威证据；正式发布前请替换或自行验证。"));
        }

        boolean weakGrounded = false;
        if (aiMeta != null) {
            Object g = aiMeta.get("groundedness");
            if ("weak".equals(g) || "ungrounded".equals(g)) {
                weakGrounded = true;
            }
            if (aiMeta.get("evidence") instanceof Map<?, ?> ev && "weak".equals(ev.get("grade"))) {
                weakGrounded = true;
            }
        }
        if (weakGrounded) {
            checks.add(check(
                    "warning",
                    "本稿是在「资料依据偏弱」情况下经确认生成的弱依据草稿，存在较多通用表述或未充分佐证的内容，发布前请务必逐条人工核实事实与数据。"
            ));
        }

        if (checks.stream().noneMatch(c -> "blocker".equals(c.get("level")))) {
            checks.add(check("pass", "基础完整性检查通过；不代表事实、版权或平台审核通过。"));
        }

        if (aiMeta != null && aiMeta.get("citations") instanceof List<?> citations && !citations.isEmpty()) {
            List<Map<String, Object>> refPool = new ArrayList<>();
            if (!sourceIds.isEmpty()) {
                for (String sid : sourceIds) {
                    Map<String, Object> s = sourceById.get(sid);
                    if (s != null) {
                        refPool.add(s);
                    }
                }
            } else {
                refPool.addAll(sources);
            }
            StringBuilder hayBuilder = new StringBuilder();
            for (Map<String, Object> s : refPool) {
                hayBuilder.append(s.getOrDefault("title", "")).append(s.getOrDefault("content", ""));
            }
            String haystack = normalizeWhitespace(hayBuilder.toString());

            List<String> mismatchedQuotes = new ArrayList<>();
            for (Object cObj : citations) {
                if (cObj instanceof Map<?, ?> cm) {
                    String rawQuote = cm.get("quote") == null ? "" : String.valueOf(cm.get("quote"));
                    String q = normalizeWhitespace(rawQuote);
                    if (q.length() >= 2 && !haystack.contains(q)) {
                        mismatchedQuotes.add(rawQuote);
                    }
                }
            }
            if (!mismatchedQuotes.isEmpty()) {
                String sample = sliceUtf16(mismatchedQuotes.get(0), 24);
                checks.add(check(
                        "warning",
                        "引用原文核对异常：有 " + mismatchedQuotes.size() + " 条引文（如“" + sample + "”）未能在关联资料原文中找到精确原句，请发布前手工比对核实。"
                ));
            } else {
                checks.add(check("pass", "本地引用原文核对通过：AI 列出的引文摘录均存在于知识库原文中。"));
            }
        }

        if (aiMeta != null && aiMeta.get("cautions") instanceof List<?> cautions) {
            for (Object c : cautions) {
                if (c instanceof String msg && !msg.isEmpty()) {
                    checks.add(check("warning", msg));
                }
            }
        }

        int bodyPoints = body.codePointCount(0, body.length());
        String profileText = String.valueOf(profile != null ? profile.getOrDefault("positioning", "") : "") + "\n"
                + String.valueOf(profile != null ? profile.getOrDefault("tone", "") : "") + "\n"
                + String.valueOf(profile != null ? profile.getOrDefault("writingRules", "") : "");
        boolean conciseMode = CONCISE_MODE_RE.matcher(profileText).find();

        if (aiMeta != null) {
            if (!conciseMode && bodyPoints < 300) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），严重短于本次起草目标 400—650 字，缺少充分的步骤展开，请人工补充。"));
            } else if (!conciseMode && bodyPoints < 400) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），略低于本次起草目标 400—650 字，建议补充具体操作细节或使用注意。"));
            } else if (bodyPoints > 650) {
                checks.add(check("warning", "当前 AI 草稿正文为 " + bodyPoints + " 个字符（按码点计），超出本次起草目标 400—650 字，建议精简冗余表述。"));
            }
        }

        checks.add(check("warning", "本次检查只运行本地文字规则，未调用 AI 核查，也未联网核查；请人工核实内容并按平台要求标注 AI 使用情况。"));
        return checks;
    }

    private ItemEntity loadItemEntityOrThrow(long userId, String itemId) {
        ItemEntity item = itemMapper.selectOne(byUserAndId(userId, itemId));
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        return item;
    }

    private void updateWithOptimisticLockOrThrow(long userId, ItemEntity entity, String conflictMessage) {
        int updated = itemMapper.update(entity, byUserAndId(userId, entity.getId()));
        if (updated == 0) {
            throw ApiException.conflict(conflictMessage);
        }
    }

    private static LambdaQueryWrapper<ItemEntity> byUserAndId(long userId, String itemId) {
        return new LambdaQueryWrapper<ItemEntity>()
                .eq(ItemEntity::getUserId, userId)
                .eq(ItemEntity::getId, itemId);
    }

    private static ItemEntity newIdeaEntity(
            long userId,
            String title,
            String angle,
            String reason,
            int estimatedMinutes,
            OffsetDateTime ts
    ) {
        ItemEntity e = new ItemEntity();
        e.setUserId(userId);
        e.setId(UUID.randomUUID().toString());
        e.setTitle(title);
        e.setAngle(angle);
        e.setReason(reason);
        e.setEstimatedMinutes(estimatedMinutes);
        e.setStatus("idea");
        e.setBody("");
        e.setRevision(0);
        e.setExternalRecord(false);
        e.setArchived(false);
        e.setCreatedAt(ts);
        e.setUpdatedAt(ts);
        return e;
    }

    private static void checkExpectedRevision(Map<String, Object> body, int currentRev, String conflictMessage) {
        if (!body.containsKey("expectedRevision")) {
            return;
        }
        Object raw = body.get("expectedRevision");
        if (!(raw instanceof Number num)) {
            throw ApiException.badRequest("版本号无效。");
        }
        double d = num.doubleValue();
        if (!Double.isFinite(d) || Math.floor(d) != d || d < 0 || d > Integer.MAX_VALUE) {
            throw ApiException.badRequest("版本号无效。");
        }
        int expected = (int) d;
        if (expected != currentRev) {
            throw ApiException.conflict(conflictMessage);
        }
    }

    private static Map<String, Object> buildSnapshot(
            int revision,
            String title,
            String body,
            String source,
            String note
    ) {
        Map<String, Object> snap = new LinkedHashMap<>();
        snap.put("id", UUID.randomUUID().toString());
        snap.put("revision", revision);
        snap.put("title", title);
        snap.put("body", body);
        snap.put("source", source);
        snap.put("note", note == null ? "" : note);
        snap.put("savedAt", WorkspaceValidation.nowIso());
        return snap;
    }

    private static Map<String, Object> check(String level, String message) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("level", level);
        c.put("message", message);
        return c;
    }

    private static String normalizeWhitespace(String s) {
        return s == null ? "" : s.replaceAll("\\s+", "");
    }

    private static String sliceUtf16(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        return s.length() <= maxLen ? s : s.substring(0, maxLen);
    }

    private static void requireObjectBody(Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求内容必须是一个对象。");
        }
    }

    private Map<String, Object> readJsonMap(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON object", ex);
        }
    }

    private List<Map<String, Object>> readJsonList(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, LIST_MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON list", ex);
        }
    }

    /**
     * Content-only fingerprint of user sources for anti-dirty-write checks.
     * Ignores transient background indexing status (indexStatus/indexedAt) so
     * async or read-time RAG indexing transitions never trigger false 409 conflicts.
     */
    public static String sourcesFingerprint(Object sourcesObj, ObjectMapper mapper) {
        if (!(sourcesObj instanceof List<?> list)) {
            return "[]";
        }
        List<Map<String, Object>> normalized = new ArrayList<>(list.size());
        for (Object entry : list) {
            if (entry instanceof Map<?, ?> m) {
                Map<String, Object> clean = new LinkedHashMap<>();
                clean.put("id", m.get("id"));
                clean.put("title", m.get("title"));
                clean.put("content", m.get("content"));
                clean.put("url", m.get("url"));
                clean.put("sourceType", m.get("sourceType"));
                clean.put("kind", m.get("kind"));
                normalized.add(clean);
            }
        }
        try {
            return mapper.writeValueAsString(normalized);
        } catch (JsonProcessingException ex) {
            return "";
        }
    }

    private String writeJson(Object value) {
        if (value == null) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException ex) {
            throw ApiException.badRequest("数据序列化失败。");
        }
    }
}
