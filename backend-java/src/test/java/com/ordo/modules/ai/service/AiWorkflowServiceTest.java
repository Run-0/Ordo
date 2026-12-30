package com.ordo.modules.ai.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class AiWorkflowServiceTest {

    @Mock
    private ConnectionService connectionService;
    @Mock
    private ConnectionRepository connectionRepository;
    @Mock
    private AiConcurrencyLockService lockService;
    @Mock
    private AiDailyBudgetService budgetService;
    @Mock
    private PythonWorkflowClient pythonWorkflowClient;
    @Mock
    private WorkspaceRepository workspaceRepository;
    @Mock
    private ItemService itemService;
    @Mock
    private ReportService reportService;

    private AiWorkflowService service;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final OrdoProperties properties = new OrdoProperties("tok", null, null, null, null);

    @BeforeEach
    void setUp() {
        service = new AiWorkflowService(
                connectionService,
                connectionRepository,
                lockService,
                budgetService,
                pythonWorkflowClient,
                workspaceRepository,
                itemService,
                reportService,
                properties,
                objectMapper
        );
    }

    private void stubGuards(long userId) {
        when(connectionService.resolveActiveLlmConfig(userId)).thenReturn(
                new ConnectionService.ResolvedLlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "sk-secret")
        );
        when(connectionRepository.getOrCreateGuardSettings(userId)).thenReturn(
                new ConnectionRepository.GuardSettingsRow(new BigDecimal("5.0000"), new BigDecimal("5.0000"), "Asia/Shanghai")
        );
        when(budgetService.currentDbDayKey()).thenReturn("2026-12-17");
        when(connectionRepository.getTodaySpentCny(userId, "2026-12-17")).thenReturn(BigDecimal.ZERO);
        when(lockService.tryAcquire(eq(userId), anyString(), anyString())).thenReturn(
                new AiConcurrencyLockService.LockHandle(userId, 1001L, "tok-1", "2026-12-17T00:00:00Z")
        );
        when(budgetService.preDeductForDay(eq(userId), any(), eq("2026-12-17"), any())).thenReturn(
                new AiDailyBudgetService.BudgetReservation(userId, "20261217", "2026-12-17", 500L)
        );
    }

    @Test
    void suggestPlanSettlesBudgetPersistsUsageAndReleasesLock() {
        long userId = 7L;
        stubGuards(userId);
        when(workspaceRepository.loadState(userId)).thenReturn(Map.of("profile", Map.of(), "sources", List.of(), "items", List.of()));
        when(itemService.calculateTimeBudget(userId)).thenReturn(Map.of("weeklyMinutes", 180, "remainingMinutes", 120));

        Map<String, Object> pyResp = new LinkedHashMap<>();
        pyResp.put("candidates", List.of(Map.of("title", "新选题", "angle", "角度", "reason", "理由", "sourceIds", List.of("s1"))));
        pyResp.put("totalMinutes", 40);
        pyResp.put("remainingMinutes", 120);
        pyResp.put("reason", "规划完成");
        pyResp.put("usageRecords", List.of(Map.of(
                "requestId", "req-1",
                "provider", "OpenAI",
                "model", "gpt-4o-mini",
                "status", "success",
                "promptTokens", 500,
                "completionTokens", 200,
                "totalTokens", 700,
                "estimatedCny", 0.0026,
                "taskLabel", "选题规划",
                "latencyMs", 950
        )));
        when(pythonWorkflowClient.runPlanWorkflow(anyMap(), anyString())).thenReturn(pyResp);

        Map<String, Object> out = service.suggestPlan(userId, Map.of("count", 1, "focus", "分部积分"));
        assertEquals(1, ((List<?>) out.get("candidates")).size());
        assertNotNull(out.get("budget"));

        verify(connectionRepository).insertUsageLog(
                eq(userId), eq("req-1"), eq("2026-12-17"), eq("OpenAI"), eq("gpt-4o-mini"),
                eq("success"), eq(500), eq(200), eq(700),
                eq(new BigDecimal("0.002600")), isNull(), eq("选题规划"), anyString(), isNull(), eq(950)
        );
        verify(budgetService).settle(any(), eq(new BigDecimal("0.002600")));
        verify(lockService).release(any());
    }

    @Test
    void postLlm422StillPersistsUsageSettlesBudgetAndPropagatesGap() {
        long userId = 8L;
        stubGuards(userId);
        when(workspaceRepository.loadState(userId)).thenReturn(Map.of("profile", Map.of(), "sources", List.of(), "items", List.of()));
        when(itemService.calculateTimeBudget(userId)).thenReturn(Map.of("remainingMinutes", 120));

        List<Map<String, Object>> spentRecords = List.of(Map.of(
                "requestId", "req-422",
                "provider", "OpenAI",
                "model", "gpt-4o-mini",
                "status", "success",
                "promptTokens", 300,
                "completionTokens", 100,
                "totalTokens", 400,
                "estimatedCny", 0.0014,
                "taskLabel", "选题规划",
                "latencyMs", 600
        ));
        when(pythonWorkflowClient.runPlanWorkflow(anyMap(), anyString())).thenThrow(
                new PythonWorkflowException(
                        HttpStatus.UNPROCESSABLE_ENTITY,
                        "资料不足",
                        "needs_materials",
                        Map.of("gapType", "model_insufficient"),
                        Map.of("grade", "weak"),
                        spentRecords
                )
        );

        ApiException ex = assertThrows(ApiException.class, () -> service.suggestPlan(userId, Map.of("count", 2)));
        assertEquals(HttpStatus.UNPROCESSABLE_ENTITY, ex.getStatus());
        assertEquals("needs_materials", ex.getCode());
        assertEquals("model_insufficient", ex.getGap().get("gapType"));

        verify(connectionRepository).insertUsageLog(
                eq(userId), eq("req-422"), eq("2026-12-17"), eq("OpenAI"), eq("gpt-4o-mini"),
                eq("success"), eq(300), eq(100), eq(400),
                eq(new BigDecimal("0.001400")), isNull(), eq("选题规划"), anyString(), isNull(), eq(600)
        );
        verify(budgetService).settle(any(), eq(new BigDecimal("0.001400")));
        verify(lockService).release(any());
    }

    @Test
    void diagnoseBlocksAtZeroCostWhenNoMeasuredData() {
        long userId = 9L;
        when(reportService.getReport(userId)).thenReturn(Map.of("measuredCount", 0));

        ApiException ex = assertThrows(ApiException.class, () -> service.diagnosePerformance(userId, Map.of("question", "怎么涨粉")));
        assertEquals(HttpStatus.BAD_REQUEST, ex.getStatus());
        assertTrue(ex.getMessage().contains("未调用模型"));
        verifyNoInteractions(lockService, budgetService, pythonWorkflowClient);
    }

    @Test
    void diagnosePersistsRecordAndReturnsSavedState() {
        long userId = 10L;
        stubGuards(userId);
        when(reportService.getReport(userId)).thenReturn(Map.of("measuredCount", 2));
        when(workspaceRepository.loadState(userId)).thenReturn(Map.of("profile", Map.of(), "sources", List.of(), "items", List.of()));

        Map<String, Object> pyDiag = new LinkedHashMap<>();
        pyDiag.put("status", "diagnosed");
        pyDiag.put("measuredCount", 2);
        pyDiag.put("directAnswer", "整体收藏高");
        pyDiag.put("coreConclusion", "点击率需提升");
        pyDiag.put("usageRecords", List.of(Map.of(
                "requestId", "req-diag",
                "status", "success",
                "promptTokens", 400,
                "completionTokens", 300,
                "totalTokens", 700,
                "estimatedCny", 0.0032
        )));
        when(pythonWorkflowClient.runDiagnoseWorkflow(anyMap(), anyString())).thenReturn(pyDiag);

        Map<String, Object> savedRec = Map.of("id", "diag-1", "coreConclusion", "点击率需提升");
        Map<String, Object> updatedState = Map.of("diagnoses", List.of(savedRec));
        when(reportService.createDiagnosis(eq(userId), anyMap())).thenReturn(updatedState);

        Map<String, Object> res = service.diagnosePerformance(userId, Map.of("question", "分析表现"));
        assertEquals(savedRec, res.get("savedRecord"));
        assertEquals(updatedState, res.get("state"));
        assertFalse(res.containsKey("usageRecords"));
        verify(budgetService).settle(any(), eq(new BigDecimal("0.003200")));
        verify(lockService).release(any());
    }

    @Test
    void reviewWithAiDetectsDirtyWriteConflict() {
        long userId = 11L;
        stubGuards(userId);
        Map<String, Object> itemBefore = Map.of(
                "id", "it-1",
                "title", "草稿标题",
                "body", "正文内容足够长且没有违禁词，用于对照核查测试。",
                "status", "draft",
                "revision", 2,
                "sourceIds", List.of("s1")
        );
        Map<String, Object> itemAfter = Map.of(
                "id", "it-1",
                "title", "草稿标题",
                "body", "正文被修改了",
                "status", "draft",
                "revision", 3,
                "sourceIds", List.of("s1")
        );
        Map<String, Object> stateBefore = Map.of("profile", Map.of(), "sources", List.of(), "items", List.of(itemBefore));
        Map<String, Object> stateAfter = Map.of("profile", Map.of(), "sources", List.of(), "items", List.of(itemAfter));
        when(workspaceRepository.loadState(userId)).thenReturn(stateBefore, stateAfter);
        when(itemService.runLocalReviewChecks(any(), any(), any(), any(), any(), any()))
                .thenReturn(List.of(Map.of("level", "pass", "message", "本地规则通过")));
        when(pythonWorkflowClient.runReviewVerifyWorkflow(anyMap(), anyString())).thenReturn(Map.of(
                "skipped", false,
                "verdict", "pass",
                "summary", "一致",
                "findings", List.of(Map.of("level", "pass", "message", "公式一致")),
                "usageRecords", List.of(Map.of("requestId", "r-v1", "status", "success", "promptTokens", 100, "completionTokens", 50, "totalTokens", 150, "estimatedCny", 0.0006))
        ));

        ApiException ex = assertThrows(ApiException.class, () -> service.reviewItemWithAi(userId, "it-1"));
        assertEquals(HttpStatus.CONFLICT, ex.getStatus());
        verify(workspaceRepository, never()).updateItemReview(anyLong(), anyString(), anyInt(), anyMap());
        verify(budgetService).settle(any(), eq(new BigDecimal("0.000600")));
        verify(lockService).release(any());
    }
}
