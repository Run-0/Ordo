package com.ordo.modules.item.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.modules.item.entity.ItemEntity;
import com.ordo.modules.item.mapper.ItemMapper;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class ItemServiceTest {

    @Mock
    private ItemMapper itemMapper;

    @Mock
    private WorkspaceRepository workspaceRepository;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final LocalStoryboardService storyboardService = new LocalStoryboardService();

    private ItemService itemService;

    @BeforeEach
    void setUp() {
        itemService = new ItemService(itemMapper, workspaceRepository, storyboardService, objectMapper);
    }

    private ItemEntity sampleItem(String status, int revision, String body) {
        ItemEntity e = new ItemEntity();
        e.setUserId(1L);
        e.setId("item-1");
        e.setTitle("一周待办分类实操");
        e.setAngle("用真实清单拆解三类任务");
        e.setReason("痛点明确");
        e.setEstimatedMinutes(40);
        e.setStatus(status);
        e.setBody(body);
        e.setRevision(revision);
        e.setArchived(false);
        e.setExternalRecord(false);
        e.setCreatedAt(OffsetDateTime.now(ZoneOffset.UTC));
        e.setUpdatedAt(OffsetDateTime.now(ZoneOffset.UTC));
        return e;
    }

    @Test
    void planTemplateAndCustomItemsAndTimeBudget() {
        when(workspaceRepository.listItems(1L)).thenReturn(List.of());
        when(workspaceRepository.loadState(1L)).thenReturn(Map.of("ok", true));

        itemService.plan(1L, Map.of("count", 2));
        verify(itemMapper, times(2)).insert(any(ItemEntity.class));

        // Custom plan with duplicate title rejected
        when(workspaceRepository.listItems(1L)).thenReturn(List.of(Map.of("title", "已有选题")));
        when(workspaceRepository.listSources(1L)).thenReturn(List.of(Map.of("id", "s1")));
        ApiException dupEx = assertThrows(ApiException.class, () -> itemService.plan(1L, Map.of(
                "items", List.of(Map.of(
                        "title", "已有选题",
                        "angle", "角度",
                        "reason", "理由",
                        "estimatedMinutes", 45,
                        "sourceIds", List.of("s1")
                ))
        )));
        assertEquals(400, dupEx.getStatus().value());
        assertTrue(dupEx.getMessage().contains("已存在"));

        // Time budget ignores published and archived items
        Map<String, Object> budget = WorkspaceValidation.calculateTimeBudget(
                Map.of("weeklyHours", 3),
                List.of(
                        Map.of("status", "draft", "archived", false, "estimatedMinutes", 50),
                        Map.of("status", "published", "archived", false, "estimatedMinutes", 60),
                        Map.of("status", "idea", "archived", true, "estimatedMinutes", 40)
                )
        );
        assertEquals(180, budget.get("totalMinutes"));
        assertEquals(50, budget.get("usedMinutes"));
        assertEquals(130, budget.get("remainingMinutes"));
        assertEquals(1, budget.get("activeCount"));
    }

    @Test
    void editInvalidatesReviewEnforcesOptimisticLockAndCapsTenVersions() throws Exception {
        // Pre-populate 10 existing snapshots so adding one more trims to 10
        List<Map<String, Object>> existingVersions = new ArrayList<>();
        for (int i = 10; i >= 1; i--) {
            existingVersions.add(Map.of(
                    "id", "v-" + i,
                    "revision", i,
                    "title", "标题-" + i,
                    "body", "正文-" + i,
                    "source", "manual",
                    "note", "",
                    "savedAt", "2026-12-01T00:00:00Z"
            ));
        }

        ItemEntity item = sampleItem("approved", 11, "第11版正文内容，足够长以测试快照保存。");
        item.setReviewJson("{\"revision\":11,\"checks\":[{\"level\":\"pass\",\"message\":\"ok\"}],\"createdAt\":\"2026-12-01T00:00:00Z\"}");
        item.setVersionsJson(objectMapper.writeValueAsString(existingVersions));

        when(itemMapper.selectOne(any())).thenReturn(item);

        // Stale expectedRevision -> 409
        ApiException staleEx = assertThrows(ApiException.class, () -> itemService.editItem(1L, "item-1", Map.of(
                "title", "新标题",
                "body", "新正文",
                "expectedRevision", 10
        )));
        assertEquals(409, staleEx.getStatus().value());

        // DB-level @Version optimistic lock conflict (update returns 0) -> 409
        when(itemMapper.update(any(ItemEntity.class), any())).thenReturn(0);
        ApiException raceEx = assertThrows(ApiException.class, () -> itemService.editItem(1L, "item-1", Map.of(
                "title", "新标题",
                "body", "新正文",
                "expectedRevision", 11
        )));
        assertEquals(409, raceEx.getStatus().value());

        // Successful edit clears review, sets status='draft', keeps revision=11 for MyBatis-Plus @Version, caps versions at 10
        ItemEntity fresh = sampleItem("approved", 11, "第11版正文内容，足够长以测试快照保存。");
        fresh.setReviewJson(item.getReviewJson());
        fresh.setVersionsJson(objectMapper.writeValueAsString(existingVersions));
        when(itemMapper.selectOne(any())).thenReturn(fresh);
        when(itemMapper.update(any(ItemEntity.class), any())).thenReturn(1);
        when(workspaceRepository.loadState(1L)).thenReturn(Map.of("ok", true));

        itemService.editItem(1L, "item-1", Map.of(
                "title", "第12版标题",
                "body", "第12版全新正文内容",
                "expectedRevision", 11,
                "versionSource", "ai-refine",
                "versionNote", "微调测试"
        ));

        ArgumentCaptor<ItemEntity> captor = ArgumentCaptor.forClass(ItemEntity.class);
        verify(itemMapper, times(2)).update(captor.capture(), any());
        ItemEntity updated = captor.getValue();
        assertEquals("draft", updated.getStatus());
        assertNull(updated.getReviewJson());
        List<?> savedVersions = objectMapper.readValue(updated.getVersionsJson(), List.class);
        assertEquals(10, savedVersions.size());
        @SuppressWarnings("unchecked")
        Map<String, Object> newest = (Map<String, Object>) savedVersions.get(0);
        assertEquals(11, newest.get("revision"));
        assertEquals("ai-refine", newest.get("source"));
        assertEquals("微调测试", newest.get("note"));
    }

    @Test
    void restoreVersionSavesCurrentAsRestoreSnapshotAndInvalidatesReview() throws Exception {
        List<Map<String, Object>> versions = List.of(Map.of(
                "id", "snap-1",
                "revision", 1,
                "title", "旧标题",
                "body", "旧正文内容",
                "source", "manual",
                "note", "",
                "savedAt", "2026-12-01T00:00:00Z"
        ));
        ItemEntity item = sampleItem("reviewed", 2, "当前第2版正文");
        item.setReviewJson("{\"revision\":2,\"checks\":[],\"createdAt\":\"2026-12-01T00:00:00Z\"}");
        item.setVersionsJson(objectMapper.writeValueAsString(versions));

        when(itemMapper.selectOne(any())).thenReturn(item);
        when(itemMapper.update(any(ItemEntity.class), any())).thenReturn(1);
        when(workspaceRepository.loadState(1L)).thenReturn(Map.of("ok", true));

        itemService.restoreVersion(1L, "item-1", Map.of("versionId", "snap-1", "expectedRevision", 2));

        ArgumentCaptor<ItemEntity> captor = ArgumentCaptor.forClass(ItemEntity.class);
        verify(itemMapper).update(captor.capture(), any());
        ItemEntity restored = captor.getValue();
        assertEquals("旧标题", restored.getTitle());
        assertEquals("旧正文内容", restored.getBody());
        assertEquals("draft", restored.getStatus());
        assertNull(restored.getReviewJson());

        List<?> savedVersions = objectMapper.readValue(restored.getVersionsJson(), List.class);
        assertEquals(2, savedVersions.size());
        @SuppressWarnings("unchecked")
        Map<String, Object> autoSnap = (Map<String, Object>) savedVersions.get(0);
        assertEquals("restore", autoSnap.get("source"));
        assertEquals("当前第2版正文", autoSnap.get("body"));
    }

    @Test
    void updateSourcesInvalidatesApprovedReviewAndDowngradesStatus() {
        ItemEntity item = sampleItem("approved", 3, "已有正文内容");
        item.setReviewJson("{\"revision\":3,\"checks\":[]}");
        when(itemMapper.selectOne(any())).thenReturn(item);
        when(workspaceRepository.listSources(1L)).thenReturn(List.of(Map.of("id", "s1"), Map.of("id", "s2")));
        when(itemMapper.update(any(ItemEntity.class), any())).thenReturn(1);
        when(workspaceRepository.loadState(1L)).thenReturn(Map.of("ok", true));

        itemService.updateItemSources(1L, "item-1", Map.of("sourceIds", List.of("s2", "s1", "s2"), "expectedRevision", 3));

        ArgumentCaptor<ItemEntity> captor = ArgumentCaptor.forClass(ItemEntity.class);
        verify(itemMapper).update(captor.capture(), any());
        assertEquals("draft", captor.getValue().getStatus());
        assertNull(captor.getValue().getReviewJson());
        verify(workspaceRepository).replaceItemSources(1L, "item-1", List.of("s2", "s1"));
    }

    @Test
    void localReviewDetectsBlockersWeakGroundednessAndCitationMismatches() {
        Map<String, Object> profile = Map.of("positioning", "分享工具", "tone", "务实", "writingRules", "");
        List<Map<String, Object>> sources = List.of(
                Map.of("id", "s-builtin", "title", "演示", "kind", "builtin", "content", "这是知识库原文里的真实句子。"),
                Map.of("id", "s-user", "title", "个人笔记", "kind", "user", "content", "把待办分成三类：必须完成、可以推进、暂缓处理。")
        );

        Map<String, Object> aiMeta = new LinkedHashMap<>();
        aiMeta.put("groundedness", "weak");
        aiMeta.put("citations", List.of(Map.of("ref", 1, "sourceTitle", "个人笔记", "quote", "原文里根本不存在的引用")));
        aiMeta.put("cautions", List.of("请复核数据口径"));

        List<Map<String, Object>> checks = itemService.runLocalReviewChecks(
                "100%有效的整理法",
                "正文含[待补充：真实案例]占位符。",
                List.of("s-builtin", "s-user"),
                sources,
                profile,
                aiMeta
        );

        assertTrue(checks.stream().anyMatch(c -> "blocker".equals(c.get("level")) && String.valueOf(c.get("message")).contains("待补充")));
        assertTrue(checks.stream().anyMatch(c -> "warning".equals(c.get("level")) && String.valueOf(c.get("message")).contains("夸大")));
        assertTrue(checks.stream().anyMatch(c -> "warning".equals(c.get("level")) && String.valueOf(c.get("message")).contains("内置演示资料")));
        assertTrue(checks.stream().anyMatch(c -> "warning".equals(c.get("level")) && String.valueOf(c.get("message")).contains("资料依据偏弱")));
        assertTrue(checks.stream().anyMatch(c -> "warning".equals(c.get("level")) && String.valueOf(c.get("message")).contains("引用原文核对异常")));
        assertTrue(checks.stream().anyMatch(c -> "warning".equals(c.get("level")) && String.valueOf(c.get("message")).contains("严重短于本次起草目标")));
    }

    @Test
    void hardPublishGateBlocksUnreviewedStaleOrBlockerItems() throws Exception {
        // 1. Draft (unreviewed) cannot approve
        ItemEntity draft = sampleItem("draft", 1, "正文");
        when(itemMapper.selectOne(any())).thenReturn(draft);
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.approveItem(1L, "item-1")).getStatus().value());

        // 2. Reviewed with blocker cannot approve
        ItemEntity withBlocker = sampleItem("reviewed", 1, "正文[待补充：图]");
        withBlocker.setReviewJson(objectMapper.writeValueAsString(Map.of(
                "revision", 1,
                "checks", List.of(Map.of("level", "blocker", "message", "仍有占位")),
                "createdAt", "2026-12-01T00:00:00Z"
        )));
        when(itemMapper.selectOne(any())).thenReturn(withBlocker);
        ApiException blockerEx = assertThrows(ApiException.class, () -> itemService.approveItem(1L, "item-1"));
        assertTrue(blockerEx.getMessage().contains("待修复项"));

        // 3. Reviewed with stale revision cannot approve
        ItemEntity staleRev = sampleItem("reviewed", 2, "正文");
        staleRev.setReviewJson(objectMapper.writeValueAsString(Map.of(
                "revision", 1,
                "checks", List.of(Map.of("level", "pass", "message", "ok")),
                "createdAt", "2026-12-01T00:00:00Z"
        )));
        when(itemMapper.selectOne(any())).thenReturn(staleRev);
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.approveItem(1L, "item-1")).getStatus().value());

        // 4. Unapproved cannot publish
        when(itemMapper.selectOne(any())).thenReturn(draft);
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.publishItem(1L, "item-1", Map.of())).getStatus().value());

        // 5. Published cannot be edited, deleted, archived, or reviewed
        ItemEntity published = sampleItem("published", 2, "最终稿");
        when(itemMapper.selectOne(any())).thenReturn(published);
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.editItem(1L, "item-1", Map.of("title", "改"))).getStatus().value());
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.deleteItem(1L, "item-1")).getStatus().value());
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.archiveItem(1L, "item-1")).getStatus().value());
        assertEquals(400, assertThrows(ApiException.class, () -> itemService.reviewItem(1L, "item-1", Map.of())).getStatus().value());
    }

    @Test
    void aiVerifyWithBlockerSkipsAiCleanlyAndWithoutBlockerReturns501() {
        ItemEntity withBlocker = sampleItem("draft", 1, "正文含[待补充：数据]");
        when(itemMapper.selectOne(any())).thenReturn(withBlocker);
        when(workspaceRepository.loadProfile(1L)).thenReturn(Map.of("positioning", "", "tone", "", "writingRules", ""));
        when(workspaceRepository.listSources(1L)).thenReturn(List.of());
        when(workspaceRepository.listItemSourceIds(1L, "item-1")).thenReturn(List.of());
        when(workspaceRepository.updateItemReview(eq(1L), eq("item-1"), eq(1), anyMap())).thenReturn(1);
        when(workspaceRepository.loadState(1L)).thenReturn(Map.of("ok", true));

        itemService.reviewItem(1L, "item-1", Map.of("aiVerify", true));
        verify(workspaceRepository).updateItemReview(eq(1L), eq("item-1"), eq(1), anyMap());

        ItemEntity clean = sampleItem("draft", 1, "这是一段完整的实操分享正文，讲清了问题背景、具体执行步骤和适用场景，不包含任何占位符或夸大宣传用语，字数已经超过八十个字符用于通过基础检查。");
        when(itemMapper.selectOne(any())).thenReturn(clean);
        ApiException ex = assertThrows(ApiException.class, () -> itemService.reviewItem(1L, "item-1", Map.of("aiVerify", true)));
        assertEquals(501, ex.getStatus().value());
    }

    @Test
    void videoStoryboardLocalWorksAndAiReturns501() {
        ItemEntity item = sampleItem("draft", 1, "第一段：先把所有待办分成三类。\n\n第二段：每天只盯必须完成的三件事。");
        when(itemMapper.selectOne(any())).thenReturn(item);

        Map<String, Object> res = itemService.videoStoryboard(1L, "item-1", Map.of("mode", "local", "aspectRatio", "16:9"));
        assertEquals("local", res.get("mode"));
        assertEquals("16:9", res.get("aspectRatio"));
        assertTrue(((List<?>) res.get("scenes")).size() >= 2);

        ApiException aiEx = assertThrows(ApiException.class, () -> itemService.videoStoryboard(1L, "item-1", Map.of("mode", "ai")));
        assertEquals(501, aiEx.getStatus().value());
    }
}
