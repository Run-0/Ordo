package com.ordo.modules.workspace.service;

import com.ordo.common.ApiException;
import com.ordo.modules.importer.service.MetricsImporterService;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class WorkspaceAndReportServiceTest {

    private WorkspaceRepository repository;
    private ApplicationEventPublisher publisher;
    private WorkspaceService workspaceService;
    private ReportService reportService;

    @BeforeEach
    void setUp() {
        repository = mock(WorkspaceRepository.class);
        publisher = mock(ApplicationEventPublisher.class);
        workspaceService = new WorkspaceService(repository, publisher);
        reportService = new ReportService(repository, new MetricsImporterService());
        when(repository.loadState(anyLong())).thenReturn(Map.of("schemaVersion", 1, "mode", "template"));
    }

    @Test
    void profileUpdateValidatesPlatformsAndAllowsPartialFields() {
        Map<String, Object> existing = new LinkedHashMap<>();
        existing.put("name", "一人效率实验室");
        existing.put("audience", "大学生");
        existing.put("positioning", "实用方法");
        existing.put("platform", "小红书图文");
        existing.put("tone", "克制");
        existing.put("writingRules", "");
        existing.put("weeklyHours", 3);
        existing.put("goal", "每周3篇");
        when(repository.loadProfile(1L)).thenReturn(existing);

        workspaceService.updateProfile(1L, Map.of(
                "platform", "小红书图文、公众号长文、小红书图文",
                "writingRules", "避免夸张承诺"
        ));

        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(repository).updateProfile(eq(1L), captor.capture());
        assertEquals("小红书图文、公众号长文", captor.getValue().get("platform"));
        assertEquals("避免夸张承诺", captor.getValue().get("writingRules"));
        assertEquals(3, captor.getValue().get("weeklyHours"));

        ApiException badPlatform = assertThrows(ApiException.class, () ->
                workspaceService.updateProfile(1L, Map.of("platform", "小红书!@#")));
        assertEquals(HttpStatus.BAD_REQUEST, badPlatform.getStatus());
    }

    @Test
    void sourceCrudPublishesIndexEventAndEnforcesReferenceProtection() {
        when(repository.countSources(1L)).thenReturn(1);

        workspaceService.createSource(1L, Map.of(
                "title", "周复盘笔记",
                "content", "记录了三周的真实执行数据。",
                "sourceType", "text"
        ));
        verify(repository).insertSource(eq(1L), anyString(), eq("周复盘笔记"), eq("记录了三周的真实执行数据。"), eq(""), eq("text"), eq("user"));
        verify(publisher).publishEvent(any(SourceIndexRequestedEvent.class));

        // Builtin cannot be modified
        when(repository.findSource(1L, "s-builtin")).thenReturn(Optional.of(Map.of("id", "s-builtin", "kind", "builtin", "title", "演示")));
        ApiException builtinEx = assertThrows(ApiException.class, () ->
                workspaceService.updateSource(1L, "s-builtin", Map.of("title", "改名")));
        assertEquals(HttpStatus.BAD_REQUEST, builtinEx.getStatus());

        // Referenced source cannot be deleted
        when(repository.findSource(1L, "s-ref")).thenReturn(Optional.of(Map.of("id", "s-ref", "kind", "user", "title", "被引用的资料")));
        when(repository.isSourceReferenced(1L, "s-ref")).thenReturn(true);
        ApiException refEx = assertThrows(ApiException.class, () -> workspaceService.deleteSource(1L, "s-ref"));
        assertEquals(HttpStatus.BAD_REQUEST, refEx.getStatus());
        verify(repository, never()).deleteSource(1L, "s-ref");
    }

    @Test
    void playbookEnforcesDuplicateMaxTotalAndMaxEnabledLimits() {
        List<Map<String, Object>> tenEnabled = new ArrayList<>();
        for (int i = 0; i < 10; i++) {
            tenEnabled.add(Map.of("id", "p-" + i, "rule", "规则 " + i, "enabled", true, "scope", List.of("draft"), "evidence", ""));
        }
        when(repository.listPlaybooks(1L)).thenReturn(tenEnabled);

        // 11th enabled rule blocked
        ApiException maxEnabledEx = assertThrows(ApiException.class, () ->
                workspaceService.createPlaybook(1L, Map.of("rule", "第11条规则", "enabled", true)));
        assertEquals(HttpStatus.BAD_REQUEST, maxEnabledEx.getStatus());

        // Disabled rule succeeds when < 20 total
        workspaceService.createPlaybook(1L, Map.of("rule", "第11条规则", "enabled", false, "scope", List.of("planning", "draft")));
        verify(repository).insertPlaybook(eq(1L), anyString(), eq("第11条规则"), eq(List.of("planning", "draft")), eq(false), eq(""));

        // Duplicate rule blocked
        ApiException dupEx = assertThrows(ApiException.class, () ->
                workspaceService.createPlaybook(1L, Map.of("rule", "规则 0", "enabled", false)));
        assertEquals(HttpStatus.BAD_REQUEST, dupEx.getStatus());
    }

    @Test
    void reportComputationAndImportApplyRulesMatchSpec() {
        Map<String, Object> m1 = new LinkedHashMap<>();
        m1.put("views", 1000);
        m1.put("likes", 80);
        m1.put("comments", 10);
        m1.put("saves", 60);
        m1.put("impressions", 5000);
        m1.put("coverCtr", 0.2);
        m1.put("shares", 12);
        m1.put("newFollowers", 9);
        m1.put("avgWatchSeconds", 40);
        m1.put("source", "xiaohongshu_export");
        m1.put("recordedAt", "2026-04-02T00:00:00Z");
        Map<String, Object> item1 = new LinkedHashMap<>();
        item1.put("id", "it-1");
        item1.put("title", "高互动图文");
        item1.put("status", "published");
        item1.put("metrics", m1);
        item1.put("publishedAt", "2026-04-01T00:00:00Z");

        Map<String, Object> report = ReportService.buildReport(List.of(item1));
        assertEquals(1, report.get("publishedCount"));
        assertEquals(1, report.get("measuredCount"));
        assertEquals(0.15, (Double) report.get("interactionRate"), 1e-6);
        @SuppressWarnings("unchecked")
        Map<String, Object> best = (Map<String, Object>) report.get("best");
        assertEquals("it-1", best.get("id"));

        // importApply rejects draft item
        when(repository.countItems(1L)).thenReturn(1);
        when(repository.findItem(1L, "draft-1")).thenReturn(Optional.of(Map.of(
                "id", "draft-1", "title", "草稿", "status", "draft", "archived", false
        )));
        ApiException draftEx = assertThrows(ApiException.class, () ->
                reportService.importApply(1L, Map.of(
                        "sourceKind", "xiaohongshu_export",
                        "updates", List.of(Map.of("itemId", "draft-1", "views", 100, "likes", 5, "comments", 1, "saves", 2))
                )));
        assertEquals(HttpStatus.BAD_REQUEST, draftEx.getStatus());

        // importApply promotes valid approved item -> published and creates external record
        Map<String, Object> approvedItem = new LinkedHashMap<>();
        approvedItem.put("id", "app-1");
        approvedItem.put("title", "已确认待发布稿");
        approvedItem.put("status", "approved");
        approvedItem.put("revision", 2);
        approvedItem.put("archived", false);
        approvedItem.put("review", Map.of("revision", 2, "checks", List.of(Map.of("level", "pass", "message", "ok"))));
        when(repository.findItem(1L, "app-1")).thenReturn(Optional.of(approvedItem));

        reportService.importApply(1L, Map.of(
                "sourceKind", "xiaohongshu_export",
                "updates", List.of(Map.of(
                        "itemId", "app-1",
                        "title", "平台改过的标题",
                        "bindPublishedTitle", true,
                        "views", 500, "likes", 40, "comments", 5, "saves", 20
                )),
                "createExternal", List.of(Map.of(
                        "title", "外部旧文",
                        "views", 300, "likes", 20, "comments", 2, "saves", 10
                ))
        ));

        verify(repository).updateItemAfterMetricsImport(
                eq(1L), eq("app-1"), eq("published"), isNull(), any(), eq("平台改过的标题"), isNull(), anyMap()
        );
        verify(repository).insertExternalPublishedItem(eq(1L), anyString(), eq("外部旧文"), isNull(), any(), anyMap());
    }
}
