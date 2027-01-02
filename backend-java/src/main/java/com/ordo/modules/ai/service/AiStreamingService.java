package com.ordo.modules.ai.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.modules.connection.service.EmbeddingService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpStatus;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import reactor.core.Disposable;
import reactor.core.publisher.Flux;

import java.io.IOException;
import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;

@Service
public class AiStreamingService {

    private static final Logger log = LoggerFactory.getLogger(AiStreamingService.class);
    private static final long SSE_TIMEOUT_MS = 160_000L;
    private static final Set<String> ALLOWED_DRAFT_KEYS = Set.of("allowWeakEvidence");
    private static final Set<String> ALLOWED_REFINE_KEYS = Set.of("instruction", "expectedRevision", "selection");
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};

    private final ConnectionService connectionService;
    private final ConnectionRepository connectionRepository;
    private final AiConcurrencyLockService lockService;
    private final AiDailyBudgetService budgetService;
    private final PythonWorkflowClient pythonWorkflowClient;
    private final WorkspaceRepository workspaceRepository;
    private final ItemService itemService;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;
    private final Executor aiSseExecutor;
    private EmbeddingService embeddingService;

    @Autowired(required = false)
    public void setEmbeddingService(EmbeddingService embeddingService) {
        this.embeddingService = embeddingService;
    }

    public AiStreamingService(
            ConnectionService connectionService,
            ConnectionRepository connectionRepository,
            AiConcurrencyLockService lockService,
            AiDailyBudgetService budgetService,
            PythonWorkflowClient pythonWorkflowClient,
            WorkspaceRepository workspaceRepository,
            ItemService itemService,
            OrdoProperties properties,
            ObjectMapper objectMapper,
            @Qualifier("aiSseExecutor") Executor aiSseExecutor
    ) {
        this.connectionService = connectionService;
        this.connectionRepository = connectionRepository;
        this.lockService = lockService;
        this.budgetService = budgetService;
        this.pythonWorkflowClient = pythonWorkflowClient;
        this.workspaceRepository = workspaceRepository;
        this.itemService = itemService;
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.aiSseExecutor = aiSseExecutor;
    }

    public Object handleAiDraft(long userId, String itemId, Map<String, Object> body, boolean sseRequested) {
        Map<String, Object> input = body == null ? Map.of() : body;
        if (input.keySet().stream().anyMatch(k -> !ALLOWED_DRAFT_KEYS.contains(k))) {
            throw ApiException.badRequest("AI 起草请求参数无效。");
        }
        boolean allowWeakEvidence = false;
        if (input.containsKey("allowWeakEvidence") && input.get("allowWeakEvidence") != null) {
            if (!(input.get("allowWeakEvidence") instanceof Boolean b)) {
                throw ApiException.badRequest("allowWeakEvidence 必须是布尔值。");
            }
            allowWeakEvidence = b;
        }

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> beforeState = workspaceRepository.loadState(userId);
        Map<String, Object> item = AiUsageSupport.findItemInState(beforeState, itemId);
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        if ("published".equals(item.get("status"))) {
            throw ApiException.badRequest("已发布内容不能由 AI 覆盖。");
        }

        int originalRevision = item.get("revision") instanceof Number n ? n.intValue() : 0;
        String originalSourcesJson = ItemService.sourcesFingerprint(beforeState.get("sources"), objectMapper);
        String originalProfileJson = AiUsageSupport.writeJsonSafe(objectMapper, beforeState.get("profile"));

        GuardedSession session = acquireGuardedSession(userId, "AI 资料起草", "studio", sseRequested);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("syncDb", true);
        payload.put("llmConfig", session.llmConfigMap);
        Map<String, Object> embeddingPayload = AiUsageSupport.resolveEmbeddingPayloadSafe(embeddingService, userId, log, "draft");
        if (embeddingPayload != null) {
            payload.put("embeddingConfig", embeddingPayload);
        }
        payload.put("state", beforeState);
        payload.put("item", item);
        payload.put("allowWeakEvidence", allowWeakEvidence);

        Function<Map<String, Object>, Map<String, Object>> onResult = result -> itemService.applyAiDraftResult(
                userId,
                itemId,
                originalRevision,
                originalSourcesJson,
                originalProfileJson,
                result,
                session.providerLabel(),
                session.active.model()
        );

        Flux<ServerSentEvent<String>> flux;
        try {
            flux = pythonWorkflowClient.streamDraftWorkflow(payload, session.traceId);
        } catch (RuntimeException ex) {
            session.settleAndReleaseOnce(List.of());
            throw ex;
        }

        if (sseRequested) {
            return createSseProxy(session, flux, onResult, "AI 起草没有完成，已保留原稿。");
        }
        return consumeSync(session, flux, onResult, "AI 起草没有完成，已保留原稿。");
    }

    public Object handleAiRefine(long userId, String itemId, Map<String, Object> body, boolean sseRequested) {
        Map<String, Object> input = body == null ? Map.of() : body;
        if (input.keySet().stream().anyMatch(k -> !ALLOWED_REFINE_KEYS.contains(k))) {
            throw ApiException.badRequest("AI 微调请求参数无效。");
        }
        Object rawInst = input.get("instruction");
        String instruction = rawInst instanceof String s ? s.trim() : "";
        if (instruction.length() < 2 || instruction.length() > 300 || instruction.indexOf('\0') >= 0) {
            throw ApiException.badRequest("请用 2 到 300 字写清你想怎么微调草稿。");
        }

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> beforeState = workspaceRepository.loadState(userId);
        Map<String, Object> item = AiUsageSupport.findItemInState(beforeState, itemId);
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        if ("published".equals(item.get("status"))) {
            throw ApiException.badRequest("已发布内容不可微调，请保留发布时版本。");
        }
        String itemBody = item.get("body") instanceof String s ? s : "";
        if (itemBody.trim().isEmpty()) {
            throw ApiException.badRequest("当前正文为空，请先写一点内容或 AI 起草后再微调。");
        }

        int originalRevision = item.get("revision") instanceof Number n ? n.intValue() : 0;
        if (input.containsKey("expectedRevision") && input.get("expectedRevision") != null) {
            if (!(input.get("expectedRevision") instanceof Number num)
                    || !Double.isFinite(num.doubleValue())
                    || Math.floor(num.doubleValue()) != num.doubleValue()
                    || num.doubleValue() < 0
                    || num.doubleValue() > Integer.MAX_VALUE) {
                throw ApiException.badRequest("版本号无效。");
            }
            int expected = num.intValue();
            if (expected != originalRevision) {
                throw ApiException.conflict("这条内容已在其他页面被修改（当前第 " + originalRevision + " 版），请先刷新再发起微调。");
            }
        }

        String originalSourcesJson = ItemService.sourcesFingerprint(beforeState.get("sources"), objectMapper);
        String originalProfileJson = AiUsageSupport.writeJsonSafe(objectMapper, beforeState.get("profile"));

        GuardedSession session = acquireGuardedSession(userId, "AI 局部微调", "studio", sseRequested);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("userId", userId);
        payload.put("llmConfig", session.llmConfigMap);
        payload.put("state", beforeState);
        payload.put("item", item);
        payload.put("instruction", instruction);
        if (input.get("selection") != null) {
            payload.put("selection", input.get("selection"));
        }

        Function<Map<String, Object>, Map<String, Object>> onResult = result -> itemService.applyAiRefineResult(
                userId,
                itemId,
                originalRevision,
                originalSourcesJson,
                originalProfileJson,
                instruction,
                result,
                session.providerLabel(),
                session.active.model()
        );

        Flux<ServerSentEvent<String>> flux;
        try {
            flux = pythonWorkflowClient.streamRefineWorkflow(payload, session.traceId);
        } catch (RuntimeException ex) {
            session.settleAndReleaseOnce(List.of());
            throw ex;
        }

        if (sseRequested) {
            return createSseProxy(session, flux, onResult, "AI 微调没有完成，已保留原稿。");
        }
        return consumeSync(session, flux, onResult, "AI 微调没有完成，已保留原稿。");
    }

    private SseEmitter createSseProxy(
            GuardedSession session,
            Flux<ServerSentEvent<String>> flux,
            Function<Map<String, Object>, Map<String, Object>> onResult,
            String fallbackError
    ) {
        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);
        AtomicBoolean terminalHandled = new AtomicBoolean(false);
        AtomicReference<Disposable> subRef = new AtomicReference<>();

        Runnable abortCleanup = () -> {
            Disposable d = subRef.getAndSet(null);
            if (d != null && !d.isDisposed()) {
                d.dispose();
            }
            if (!session.isSettled()) {
                runSseTaskSafe(() -> session.settleAndReleaseOnce(List.of()));
            }
        };

        lockService.registerCancelHook(session.lockHandle, () -> {
            if (terminalHandled.compareAndSet(false, true)) {
                sendSseErrorAndComplete(emitter, Map.of(
                        "error", "已停止生成，原稿已保留。",
                        "code", "USER_CANCELLED",
                        "status", 499
                ));
            }
            abortCleanup.run();
        });

        emitter.onCompletion(abortCleanup);
        emitter.onTimeout(() -> {
            if (terminalHandled.compareAndSet(false, true)) {
                sendSseErrorAndComplete(emitter, Map.of("error", "流式生成超时，已保留原稿。", "status", 504));
            }
            abortCleanup.run();
        });
        emitter.onError(err -> abortCleanup.run());

        Disposable disposable = flux.subscribe(
                sse -> {
                    String eventName = sse.event() == null ? "message" : sse.event();
                    String rawData = sse.data();
                    if (rawData == null || rawData.isBlank()) {
                        return;
                    }
                    if ("status".equals(eventName) || "delta".equals(eventName)) {
                        if (terminalHandled.get()) {
                            return;
                        }
                        try {
                            emitter.send(SseEmitter.event()
                                    .name(eventName)
                                    .data(rawData));
                        } catch (IOException | IllegalStateException ex) {
                            log.debug("Client disconnected during SSE {}: {}", eventName, ex.getMessage());
                            terminalHandled.set(true);
                            abortCleanup.run();
                        }
                        return;
                    }

                    if ("result".equals(eventName)) {
                        if (!terminalHandled.compareAndSet(false, true)) {
                            return;
                        }
                        Map<String, Object> parsed = parseJsonObjectSafe(rawData);
                        List<Map<String, Object>> usageRecords = AiUsageSupport.extractUsageRecords(parsed);
                        runSseTaskSafe(() -> {
                            try {
                                session.settleUsageOnce(usageRecords);
                                Map<String, Object> donePayload = onResult.apply(parsed);
                                session.releaseLockOnce();
                                sendSseEventAndComplete(emitter, "done", donePayload);
                            } catch (ApiException apiEx) {
                                session.releaseLockOnce();
                                sendSseErrorAndComplete(emitter, toErrorPayload(apiEx));
                            } catch (Exception ex) {
                                log.error("Failed to finalize streaming workflow result: {}", ex.getMessage(), ex);
                                session.releaseLockOnce();
                                sendSseErrorAndComplete(emitter, Map.of("error", fallbackError, "status", 500));
                            } finally {
                                session.settleAndReleaseOnce(List.of());
                            }
                        });
                        return;
                    }

                    if ("error".equals(eventName)) {
                        if (!terminalHandled.compareAndSet(false, true)) {
                            return;
                        }
                        Map<String, Object> parsed = parseJsonObjectSafe(rawData);
                        finishSseWithError(session, emitter, AiUsageSupport.extractUsageRecords(parsed), stripInternalErrorFields(parsed, fallbackError));
                    }
                },
                err -> {
                    if (terminalHandled.compareAndSet(false, true)) {
                        log.warn("Upstream Python SSE stream failed: {}", err.getMessage());
                        finishSseWithError(session, emitter, List.of(), Map.of("error", "AI 智能体流式连接中断，已保留原稿。", "status", 503));
                    }
                },
                () -> {
                    if (terminalHandled.compareAndSet(false, true)) {
                        finishSseWithError(session, emitter, List.of(), Map.of("error", "流式连接意外结束，已保留原稿。", "status", 502));
                    }
                }
        );

        subRef.set(disposable);
        return emitter;
    }

    private void finishSseWithError(
            GuardedSession session,
            SseEmitter emitter,
            List<Map<String, Object>> usageRecords,
            Map<String, Object> errorPayload
    ) {
        runSseTaskSafe(() -> {
            try {
                session.settleAndReleaseOnce(usageRecords);
                sendSseErrorAndComplete(emitter, errorPayload);
            } finally {
                session.settleAndReleaseOnce(List.of());
            }
        });
    }

    private void runSseTaskSafe(Runnable task) {
        try {
            aiSseExecutor.execute(task);
        } catch (RuntimeException ex) {
            log.warn("aiSseExecutor rejected cleanup task, running inline fallback: {}", ex.getMessage());
            task.run();
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> consumeSync(
            GuardedSession session,
            Flux<ServerSentEvent<String>> flux,
            Function<Map<String, Object>, Map<String, Object>> onResult,
            String fallbackError
    ) {
        Map<String, Object> terminalResult = null;
        Map<String, Object> terminalError = null;
        try {
            Iterable<ServerSentEvent<String>> events = flux.toIterable();
            for (ServerSentEvent<String> sse : events) {
                String eventName = sse.event() == null ? "message" : sse.event();
                String rawData = sse.data();
                if (rawData == null || rawData.isBlank()) {
                    continue;
                }
                if ("result".equals(eventName)) {
                    terminalResult = parseJsonObjectSafe(rawData);
                    break;
                }
                if ("error".equals(eventName)) {
                    terminalError = parseJsonObjectSafe(rawData);
                    break;
                }
            }

            if (terminalError != null) {
                session.settleAndReleaseOnce(AiUsageSupport.extractUsageRecords(terminalError));
                throw toApiException(terminalError, fallbackError);
            }
            if (terminalResult == null) {
                session.settleAndReleaseOnce(List.of());
                throw new ApiException(HttpStatus.BAD_GATEWAY, fallbackError);
            }
            session.settleUsageOnce(AiUsageSupport.extractUsageRecords(terminalResult));
            return onResult.apply(terminalResult);
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            log.warn("Synchronous SSE consumption failed: {}", ex.getMessage());
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "AI 智能体服务暂时不可用或响应超时，请稍后重试。");
        } finally {
            session.settleAndReleaseOnce(List.of());
        }
    }

    private GuardedSession acquireGuardedSession(long userId, String taskLabel, String page, boolean sseRequested) {
        ConnectionService.ResolvedLlmConfig active = connectionService.resolveActiveLlmConfig(userId);
        ConnectionRepository.GuardSettingsRow guardSettings = connectionRepository.getOrCreateGuardSettings(userId);
        String dayKey = budgetService.currentDbDayKey();
        BigDecimal dbTodaySpent = connectionRepository.getTodaySpentCny(userId, dayKey);
        String traceId = AiUsageSupport.currentTraceId();

        AiConcurrencyLockService.LockHandle lockHandle = sseRequested
                ? lockService.tryAcquireAsync(userId, taskLabel, page)
                : lockService.tryAcquire(userId, taskLabel, page);
        AiDailyBudgetService.BudgetReservation reservation;
        try {
            reservation = budgetService.preDeductForDay(userId, guardSettings.dailyLimitCny(), dayKey, dbTodaySpent);
        } catch (RuntimeException ex) {
            lockService.release(lockHandle);
            throw ex;
        }

        Map<String, Object> llmConfig = AiUsageSupport.buildLlmConfigMap(active, properties.guard().allowLocalHttp());
        return new GuardedSession(userId, taskLabel, traceId, active, lockHandle, reservation, llmConfig);
    }

    private final class GuardedSession {
        private final long userId;
        private final String taskLabel;
        private final String traceId;
        private final ConnectionService.ResolvedLlmConfig active;
        private final AiConcurrencyLockService.LockHandle lockHandle;
        private final AiDailyBudgetService.BudgetReservation reservation;
        private final Map<String, Object> llmConfigMap;
        private final AtomicBoolean usageSettled = new AtomicBoolean(false);
        private final AtomicBoolean lockReleased = new AtomicBoolean(false);

        private GuardedSession(
                long userId,
                String taskLabel,
                String traceId,
                ConnectionService.ResolvedLlmConfig active,
                AiConcurrencyLockService.LockHandle lockHandle,
                AiDailyBudgetService.BudgetReservation reservation,
                Map<String, Object> llmConfigMap
        ) {
            this.userId = userId;
            this.taskLabel = taskLabel;
            this.traceId = traceId;
            this.active = active;
            this.lockHandle = lockHandle;
            this.reservation = reservation;
            this.llmConfigMap = llmConfigMap;
        }

        private String providerLabel() {
            return (active.providerName() != null && !active.providerName().isBlank())
                    ? active.providerName()
                    : active.providerId();
        }

        private boolean isSettled() {
            return usageSettled.get() && lockReleased.get();
        }

        private void settleUsageOnce(List<Map<String, Object>> usageRecords) {
            if (!usageSettled.compareAndSet(false, true)) {
                return;
            }
            BigDecimal actualCny = BigDecimal.ZERO;
            try {
                actualCny = AiUsageSupport.persistAndSumUsage(
                        connectionRepository, userId, reservation.dbDayKey(), active, taskLabel, traceId, usageRecords
                );
            } catch (Exception ex) {
                log.error("Failed to persist streaming usage logs userId={}: {}", userId, ex.getMessage());
            } finally {
                try {
                    budgetService.settle(reservation, actualCny);
                } catch (Exception ex) {
                    log.error("Failed to settle streaming Redis budget userId={}: {}", userId, ex.getMessage());
                }
            }
        }

        private void releaseLockOnce() {
            if (!lockReleased.compareAndSet(false, true)) {
                return;
            }
            try {
                lockService.release(lockHandle);
            } catch (Exception ex) {
                log.error("Failed to release streaming Redisson lock userId={}: {}", userId, ex.getMessage());
            }
        }

        private void settleAndReleaseOnce(List<Map<String, Object>> usageRecords) {
            try {
                settleUsageOnce(usageRecords);
            } finally {
                releaseLockOnce();
            }
        }
    }

    private void sendSseEventAndComplete(SseEmitter emitter, String eventName, Object payload) {
        try {
            emitter.send(SseEmitter.event().name(eventName).data(objectMapper.writeValueAsString(payload)));
            emitter.complete();
        } catch (IOException | IllegalStateException ex) {
            log.debug("SSE emitter already closed when sending {}: {}", eventName, ex.getMessage());
        }
    }

    private void sendSseErrorAndComplete(SseEmitter emitter, Map<String, Object> errorPayload) {
        sendSseEventAndComplete(emitter, "error", errorPayload);
    }

    private static Map<String, Object> toErrorPayload(ApiException ex) {
        return buildErrorMap(ex.getMessage(), ex.getStatus().value(), ex.getCode(), ex.getGap(), ex.getDetails());
    }

    private static Map<String, Object> stripInternalErrorFields(Map<String, Object> raw, String fallbackError) {
        String msg = raw.get("error") instanceof String s && !s.isBlank() ? s : fallbackError;
        int status = raw.get("status") instanceof Number n ? n.intValue() : 500;
        String code = raw.get("code") instanceof String c && !c.isBlank() ? c : null;
        Object gap = raw.get("gap") instanceof Map<?, ?> g ? g : null;
        Object details = raw.get("details") instanceof Map<?, ?> d ? d : null;
        return buildErrorMap(msg, status, code, gap, details);
    }

    private static Map<String, Object> buildErrorMap(String msg, int status, String code, Object gap, Object details) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("error", msg);
        out.put("status", status);
        if (code != null && !code.isBlank()) out.put("code", code);
        if (gap != null) out.put("gap", gap);
        if (details != null) out.put("details", details);
        return out;
    }

    @SuppressWarnings("unchecked")
    private static ApiException toApiException(Map<String, Object> raw, String fallbackError) {
        String msg = raw.get("error") instanceof String s && !s.isBlank() ? s : fallbackError;
        int codeInt = raw.get("status") instanceof Number n ? n.intValue() : 500;
        HttpStatus status = HttpStatus.resolve(codeInt);
        if (status == null) status = HttpStatus.INTERNAL_SERVER_ERROR;
        String code = raw.get("code") instanceof String c && !c.isBlank() ? c : null;
        Map<String, Object> gap = raw.get("gap") instanceof Map<?, ?> g ? (Map<String, Object>) g : null;
        Map<String, Object> details = raw.get("details") instanceof Map<?, ?> d ? (Map<String, Object>) d : null;
        return new ApiException(status, msg, code, details, gap, null);
    }

    private Map<String, Object> parseJsonObjectSafe(String raw) {
        try {
            return objectMapper.readValue(raw, MAP_TYPE);
        } catch (Exception ex) {
            return Map.of();
        }
    }
}
