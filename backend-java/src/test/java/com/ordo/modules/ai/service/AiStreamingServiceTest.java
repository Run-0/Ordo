package com.ordo.modules.ai.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Sinks;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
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
class AiStreamingServiceTest {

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

    private AiStreamingService service;
    private ObjectMapper objectMapper;
    private AiConcurrencyLockService.LockHandle lockHandle;
    private AiDailyBudgetService.BudgetReservation reservation;

    @BeforeEach
    void setUp() {
        objectMapper = new ObjectMapper();
        OrdoProperties props = new OrdoProperties("dev-token", null, null, null, null);
        Executor directExecutor = Runnable::run;
        service = new AiStreamingService(
                connectionService,
                connectionRepository,
                lockService,
                budgetService,
                pythonWorkflowClient,
                workspaceRepository,
                itemService,
                props,
                objectMapper,
                directExecutor
        );

        lockHandle = new AiConcurrencyLockService.LockHandle(1L, 101L, "tok-1", "2026-12-17T00:00:00Z");
        reservation = new AiDailyBudgetService.BudgetReservation(1L, "20261217", "2026-12-17", 500L);
    }

    private void stubGuardSuccess(boolean sseRequested) {
        when(connectionService.resolveActiveLlmConfig(1L)).thenReturn(
                new ConnectionService.ResolvedLlmConfig(
                        "CustomOpenAI",
                        "Mock",
                        "http://127.0.0.1:18099/v1",
                        "gpt-4o-mini",
                        "sk-test"
                )
        );
        when(connectionRepository.getOrCreateGuardSettings(1L)).thenReturn(
                new ConnectionRepository.GuardSettingsRow(new BigDecimal("5.0000"), new BigDecimal("5.0000"), "Asia/Shanghai")
        );
        when(budgetService.currentDbDayKey()).thenReturn("2026-12-17");
        when(connectionRepository.getTodaySpentCny(1L, "2026-12-17")).thenReturn(BigDecimal.ZERO);
        if (sseRequested) {
            when(lockService.tryAcquireAsync(eq(1L), anyString(), anyString())).thenReturn(lockHandle);
        } else {
            when(lockService.tryAcquire(eq(1L), anyString(), anyString())).thenReturn(lockHandle);
        }
        when(budgetService.preDeductForDay(eq(1L), any(), eq("2026-12-17"), any())).thenReturn(reservation);
    }

    private Map<String, Object> sampleState() {
        return Map.of(
                "profile", Map.of("platform", "小红书"),
                "sources", List.of(Map.of("id", "s1", "title", "资料1", "content", "内容")),
                "items", List.of(Map.of(
                        "id", "item-1",
                        "title", "选题1",
                        "body", "已有草稿正文内容，用于微调测试。",
                        "status", "draft",
                        "revision", 2
                ))
        );
    }

    @Test
    void draftSyncPre422ErrorStillBillsQueryExpansionUsageAndReleasesLock() throws Exception {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(false);

        String errJson = objectMapper.writeValueAsString(Map.of(
                "error", "资料相关性偏弱，已暂停起草。",
                "status", 422,
                "code", "weak_evidence",
                "details", Map.of("grade", "weak", "canProceedWithWeakEvidence", true),
                "usageRecords", List.of(Map.of(
                        "requestId", "req-expand-1",
                        "provider", "CustomOpenAI",
                        "model", "gpt-4o-mini",
                        "status", "success",
                        "promptTokens", 100,
                        "completionTokens", 30,
                        "totalTokens", 130,
                        "estimatedCny", 0.00044,
                        "taskLabel", "资料检索词",
                        "latencyMs", 85
                ))
        ));

        when(pythonWorkflowClient.streamDraftWorkflow(anyMap(), anyString())).thenReturn(
                Flux.just(
                        ServerSentEvent.<String>builder().event("status").data("{\"message\":\"检索中\"}").build(),
                        ServerSentEvent.<String>builder().event("error").data(errJson).build()
                )
        );

        ApiException ex = assertThrows(
                ApiException.class,
                () -> service.handleAiDraft(1L, "item-1", Map.of(), false)
        );

        assertEquals(HttpStatus.UNPROCESSABLE_ENTITY, ex.getStatus());
        assertEquals("weak_evidence", ex.getCode());
        assertTrue(Boolean.TRUE.equals(ex.getDetails().get("canProceedWithWeakEvidence")));

        verify(connectionRepository, times(1)).insertUsageLog(
                eq(1L),
                eq("req-expand-1"),
                eq("2026-12-17"),
                eq("CustomOpenAI"),
                eq("gpt-4o-mini"),
                eq("success"),
                eq(100),
                eq(30),
                eq(130),
                eq(new BigDecimal("0.000440")),
                any(),
                eq("资料检索词"),
                anyString(),
                any(),
                eq(85)
        );
        verify(budgetService, times(1)).settle(eq(reservation), eq(new BigDecimal("0.000440")));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void draftSyncAntiDirtyWriteConflictStillBillsUsageAndReleasesLock() throws Exception {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(false);

        String resJson = objectMapper.writeValueAsString(Map.of(
                "title", "新草稿标题",
                "body", "这是足够长的草稿正文内容，用来模拟生成完成但期间用户手动修改导致的版本冲突。",
                "sourceIds", List.of("s1"),
                "usageRecords", List.of(Map.of(
                        "requestId", "req-draft-1",
                        "status", "success",
                        "promptTokens", 300,
                        "completionTokens", 200,
                        "totalTokens", 500,
                        "estimatedCny", 0.0022,
                        "ttftMs", 42,
                        "latencyMs", 310
                ))
        ));

        when(pythonWorkflowClient.streamDraftWorkflow(anyMap(), anyString())).thenReturn(
                Flux.just(ServerSentEvent.<String>builder().event("result").data(resJson).build())
        );
        when(itemService.applyAiDraftResult(
                eq(1L), eq("item-1"), eq(2), anyString(), anyString(), anyMap(), anyString(), anyString()
        )).thenThrow(ApiException.conflict("生成期间内容或资料已变化"));

        ApiException ex = assertThrows(
                ApiException.class,
                () -> service.handleAiDraft(1L, "item-1", Map.of(), false)
        );

        assertEquals(HttpStatus.CONFLICT, ex.getStatus());
        verify(budgetService, times(1)).settle(eq(reservation), eq(new BigDecimal("0.002200")));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void refineSseModeCompletesAndReleasesGuardOnStreamResult() throws Exception {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(true);

        Sinks.Many<ServerSentEvent<String>> sink = Sinks.many().unicast().onBackpressureBuffer();
        when(pythonWorkflowClient.streamRefineWorkflow(anyMap(), anyString())).thenReturn(sink.asFlux());

        when(itemService.applyAiRefineResult(
                eq(1L), eq("item-1"), eq(2), anyString(), anyString(), eq("把语气改直白"), anyMap(), anyString(), anyString()
        )).thenReturn(Map.of(
                "state", sampleState(),
                "changeSummary", "已改直白",
                "mode", "selection",
                "undoVersionId", "ver-1"
        ));

        Object out = service.handleAiRefine(
                1L,
                "item-1",
                Map.of("instruction", "把语气改直白", "expectedRevision", 2),
                true
        );
        assertInstanceOf(SseEmitter.class, out);

        sink.tryEmitNext(ServerSentEvent.<String>builder().event("status").data("{\"message\":\"改写中\"}").build());
        sink.tryEmitNext(ServerSentEvent.<String>builder().event("delta").data("{\"body\":\"流式正文\"}").build());
        sink.tryEmitNext(ServerSentEvent.<String>builder().event("result").data(
                objectMapper.writeValueAsString(Map.of(
                        "mode", "selection",
                        "title", "选题1",
                        "body", "改写后的正文内容",
                        "changeSummary", "已改直白",
                        "usageRecords", List.of(Map.of(
                                "requestId", "req-ref-1",
                                "status", "success",
                                "promptTokens", 150,
                                "completionTokens", 50,
                                "totalTokens", 200,
                                "estimatedCny", 0.0007,
                                "ttftMs", 25,
                                "latencyMs", 120
                        ))
                ))
        ).build());
        sink.tryEmitComplete();

        verify(itemService, times(1)).applyAiRefineResult(
                eq(1L), eq("item-1"), eq(2), anyString(), anyString(), eq("把语气改直白"), anyMap(), anyString(), anyString()
        );
        verify(budgetService, times(1)).settle(eq(reservation), eq(new BigDecimal("0.000700")));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void sseUpstreamFailureSettlesZeroAndReleasesLockOnce() {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(true);

        when(pythonWorkflowClient.streamDraftWorkflow(anyMap(), anyString()))
                .thenReturn(Flux.error(new RuntimeException("connection reset")));

        Object out = service.handleAiDraft(1L, "item-1", Map.of(), true);
        assertInstanceOf(SseEmitter.class, out);

        verify(budgetService, times(1)).settle(eq(reservation), eq(BigDecimal.ZERO));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void truncatedFailedRecordWithBilledCostStillCountsTowardDailyBudget() throws Exception {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(false);

        String errJson = objectMapper.writeValueAsString(Map.of(
                "error", "模型返回内容不完整或被截断（finish_reason=length）",
                "status", 502,
                "usageRecords", List.of(Map.of(
                        "requestId", "req-trunc-1",
                        "provider", "CustomOpenAI",
                        "model", "gpt-4o-mini",
                        "status", "failed",
                        "promptTokens", 1000,
                        "completionTokens", 1600,
                        "totalTokens", 2600,
                        "estimatedCny", 0.0148,
                        "taskLabel", "AI 资料起草",
                        "latencyMs", 900
                ))
        ));
        when(pythonWorkflowClient.streamDraftWorkflow(anyMap(), anyString())).thenReturn(
                Flux.just(ServerSentEvent.<String>builder().event("error").data(errJson).build())
        );

        assertThrows(ApiException.class, () -> service.handleAiDraft(1L, "item-1", Map.of(), false));
        verify(budgetService, times(1)).settle(eq(reservation), eq(new BigDecimal("0.014800")));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void sseCleanupFallsBackInlineWhenExecutorRejects() {
        OrdoProperties props = new OrdoProperties("dev-token", null, null, null, null);
        Executor rejectingExecutor = r -> {
            throw new java.util.concurrent.RejectedExecutionException("pool saturated");
        };
        AiStreamingService rejectingService = new AiStreamingService(
                connectionService,
                connectionRepository,
                lockService,
                budgetService,
                pythonWorkflowClient,
                workspaceRepository,
                itemService,
                props,
                objectMapper,
                rejectingExecutor
        );
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());
        stubGuardSuccess(true);
        when(pythonWorkflowClient.streamDraftWorkflow(anyMap(), anyString()))
                .thenReturn(Flux.error(new RuntimeException("boom")));

        Object out = rejectingService.handleAiDraft(1L, "item-1", Map.of(), true);
        assertInstanceOf(SseEmitter.class, out);
        verify(budgetService, times(1)).settle(eq(reservation), eq(BigDecimal.ZERO));
        verify(lockService, times(1)).release(eq(lockHandle));
    }

    @Test
    void refineRejectsExpectedRevisionMismatchBeforeAcquiringLock() {
        when(workspaceRepository.loadState(1L)).thenReturn(sampleState());

        ApiException ex = assertThrows(
                ApiException.class,
                () -> service.handleAiRefine(
                        1L,
                        "item-1",
                        Map.of("instruction", "改写开头", "expectedRevision", 99),
                        true
                )
        );
        assertEquals(HttpStatus.CONFLICT, ex.getStatus());
        verify(lockService, times(0)).tryAcquire(anyLong(), anyString(), anyString());
    }
}
