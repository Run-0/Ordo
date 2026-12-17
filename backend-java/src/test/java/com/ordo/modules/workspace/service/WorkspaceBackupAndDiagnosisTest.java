package com.ordo.modules.workspace.service;

import com.ordo.common.ApiException;
import com.ordo.modules.importer.service.MetricsImporterService;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.context.ApplicationEventPublisher;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class WorkspaceBackupAndDiagnosisTest {

    @Mock
    private WorkspaceRepository workspaceRepository;

    @Mock
    private ApplicationEventPublisher eventPublisher;

    private WorkspaceBackupService backupService;
    private ReportService reportService;

    @BeforeEach
    void setUp() {
        backupService = new WorkspaceBackupService(workspaceRepository, eventPublisher);
        reportService = new ReportService(workspaceRepository, new MetricsImporterService());
    }

    private Map<String, Object> validDiagnosisPayload() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("question", "为什么最近收藏低？");
        body.put("measuredCount", 4);
        body.put("model", "deepseek-chat");
        body.put("provider", "deepseek");
        body.put("directAnswer", "标题偏泛，缺少具体步骤清单。");
        body.put("coreConclusion", "带明确数字和可执行模板的笔记收藏率高出 2 倍。");
        body.put("comparisons", List.of(Map.of("label", "标题结构", "detail", "清单型标题收藏率显著更高")));
        body.put("concreteFixes", List.of(Map.of("area", "开头三行", "beforeOrIssue", "太啰嗦", "suggestion", "第一句直接给结果")));
        body.put("nextTopics", List.of(Map.of(
                "title", "一周待办三分类实操模板",
                "angle", "附可直接套用的表格",
                "reason", "贴合高收藏特征",
                "estimatedMinutes", 40,
                "sourceIds", List.of("s1", "nonexistent-source")
        )));
        body.put("suggestedRules", List.of(Map.of("rule", "标题必带场景或动作词", "evidence", "4篇对比", "reason", "提升点击率")));
        body.put("staleRuleHints", List.of());
        return body;
    }

    private Map<String, Object> validBackupState() {
        Map<String, Object> profile = new LinkedHashMap<>();
        profile.put("name", "一人效率实验室");
        profile.put("audience", "大学生和职场新人");
        profile.put("positioning", "亲自验证的工具方法");
        profile.put("platform", "小红书图文");
        profile.put("tone", "清楚具体");
        profile.put("writingRules", "");
        profile.put("weeklyHours", 4);
        profile.put("goal", "每周 3 篇");

        Map<String, Object> source = new LinkedHashMap<>();
        source.put("id", "s1");
        source.put("title", "我的实操笔记");
        source.put("content", "具体步骤和真实记录内容");
        source.put("url", "https://example.com/note");
        source.put("kind", "user");
        source.put("sourceType", "text");
        source.put("createdAt", "2026-12-01T00:00:00Z");

        Map<String, Object> review = new LinkedHashMap<>();
        review.put("revision", 2);
        review.put("createdAt", "2026-12-02T00:00:00Z");
        review.put("checks", List.of(Map.of("level", "pass", "message", "基础检查通过")));

        Map<String, Object> metrics = new LinkedHashMap<>();
        metrics.put("views", 1200);
        metrics.put("likes", 80);
        metrics.put("comments", 12);
        metrics.put("saves", 65);
        metrics.put("recordedAt", "2026-12-03T00:00:00Z");
        metrics.put("source", "manual");

        Map<String, Object> item = new LinkedHashMap<>();
        item.put("id", "i1");
        item.put("title", "测试已发布笔记");
        item.put("angle", "角度");
        item.put("reason", "理由");
        item.put("estimatedMinutes", 40);
        item.put("status", "published");
        item.put("body", "完整正文内容");
        item.put("sourceIds", List.of("s1"));
        item.put("revision", 2);
        item.put("review", review);
        item.put("publishedUrl", null);
        item.put("publishedAt", "2026-12-02T08:00:00Z");
        item.put("publishedTitle", null);
        item.put("metrics", metrics);
        item.put("externalRecord", false);
        item.put("archived", false);
        item.put("createdAt", "2026-12-01T01:00:00Z");
        item.put("updatedAt", "2026-12-03T00:00:00Z");

        Map<String, Object> state = new LinkedHashMap<>();
        state.put("schemaVersion", 1);
        state.put("mode", "template");
        state.put("profile", profile);
        state.put("sources", List.of(source));
        state.put("items", List.of(item));
        state.put("playbook", List.of());
        state.put("diagnoses", List.of());
        state.put("events", List.of(Map.of(
                "id", "e1",
                "type", "setup",
                "message", "初始化完成",
                "createdAt", "2026-12-01T00:00:00Z"
        )));
        return state;
    }

    @Test
    @SuppressWarnings("unchecked")
    void buildDiagnosisRecordFiltersInvalidSourcesAndReportServicePersistsAndDeletes() {
        Map<String, Object> rec = WorkspaceValidation.buildDiagnosisRecord(validDiagnosisPayload(), Set.of("s1"));
        List<Map<String, Object>> topics = (List<Map<String, Object>>) rec.get("nextTopics");
        assertEquals(List.of("s1"), topics.get(0).get("sourceIds"));
        assertEquals(false, topics.get(0).get("needsMaterials"));

        when(workspaceRepository.listSources(5L)).thenReturn(List.of(Map.of("id", "s1")));
        when(workspaceRepository.loadState(5L)).thenReturn(Map.of("ok", true));

        reportService.createDiagnosis(5L, validDiagnosisPayload());
        verify(workspaceRepository).insertDiagnosisAndPrune(eq(5L), anyMap());

        when(workspaceRepository.findDiagnosis(5L, "d-missing")).thenReturn(Optional.empty());
        assertEquals(404, assertThrows(ApiException.class, () -> reportService.deleteDiagnosis(5L, "d-missing")).getStatus().value());

        when(workspaceRepository.findDiagnosis(5L, "d1")).thenReturn(Optional.of(Map.of("id", "d1")));
        reportService.deleteDiagnosis(5L, "d1");
        verify(workspaceRepository).deleteDiagnosis(5L, "d1");
    }

    @Test
    @SuppressWarnings("unchecked")
    void validStoredStateValidatesInvariantsAndImportBackupPublishesIndexEvents() {
        Map<String, Object> valid = validBackupState();
        assertTrue(WorkspaceBackupService.isValidStoredState(valid));

        // Tamper: published item with blocker check in review must be rejected
        Map<String, Object> bad = validBackupState();
        Map<String, Object> item = ((List<Map<String, Object>>) bad.get("items")).get(0);
        Map<String, Object> rev = (Map<String, Object>) item.get("review");
        rev.put("checks", List.of(Map.of("level", "blocker", "message", "占位符未删")));
        assertFalse(WorkspaceBackupService.isValidStoredState(bad));

        // Tamper: unknown sourceId referenced by item must be rejected
        Map<String, Object> badRef = validBackupState();
        ((List<Map<String, Object>>) badRef.get("items")).get(0).put("sourceIds", List.of("missing-id"));
        assertFalse(WorkspaceBackupService.isValidStoredState(badRef));

        // Import invalid throws 400
        assertEquals(400, assertThrows(ApiException.class, () -> backupService.importBackup(9L, bad)).getStatus().value());

        // Import valid calls replaceAllWorkspaceData and publishes SourceIndexRequestedEvent for each source
        when(workspaceRepository.replaceAllWorkspaceData(eq(9L), anyMap())).thenReturn(List.of("s1"));
        when(workspaceRepository.loadState(9L)).thenReturn(valid);

        backupService.importBackup(9L, valid);
        ArgumentCaptor<SourceIndexRequestedEvent> evtCaptor = ArgumentCaptor.forClass(SourceIndexRequestedEvent.class);
        verify(eventPublisher, times(1)).publishEvent(evtCaptor.capture());
        assertEquals(9L, evtCaptor.getValue().userId());
        assertEquals("s1", evtCaptor.getValue().sourceId());
        assertEquals("import-backup", evtCaptor.getValue().action());
    }
}
