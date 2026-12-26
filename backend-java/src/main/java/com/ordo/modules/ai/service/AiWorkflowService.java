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
import com.ordo.modules.connection.service.EmbeddingService;
import com.ordo.modules.item.service.ItemService;
import com.ordo.modules.report.service.ReportService;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.BiFunction;

@Service
public class AiWorkflowService {

    private static final Set<String> ALLOWED_PLAN_KEYS = Set.of("count", "focus", "allowWeakEvidence", "unusedOnly");
    private static final Set<String> ALLOWED_DIAGNOSE_KEYS = Set.of("question", "trendHint", "focus");
    private static final Set<String> ALLOWED_STORYBOARD_KEYS = Set.of("mode", "aspectRatio");

    private final ConnectionService connectionService;
    private final ConnectionRepository connectionRepository;
    private final AiConcurrencyLockService lockService;
    private final AiDailyBudgetService budgetService;
    private final PythonWorkflowClient pythonWorkflowClient;
    private final WorkspaceRepository workspaceRepository;
    private final ItemService itemService;
    private final ReportService reportService;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;
    private EmbeddingService embeddingService;

    @org.springframework.beans.factory.annotation.Autowired(required = false)
    public void setEmbeddingService(EmbeddingService embeddingService) {
        this.embeddingService = embeddingService;
    }

    public AiWorkflowService(
            ConnectionService connectionService,
            ConnectionRepository connectionRepository,
            AiConcurrencyLockService lockService,
            AiDailyBudgetService budgetService,
            PythonWorkflowClient pythonWorkflowClient,
            WorkspaceRepository workspaceRepository,
            ItemService itemService,
            ReportService reportService,
            OrdoProperties properties,
            ObjectMapper objectMapper
    ) {
        this.connectionService = connectionService;
        this.connectionRepository = connectionRepository;
        this.lockService = lockService;
        this.budgetService = budgetService;
        this.pythonWorkflowClient = pythonWorkflowClient;
        this.workspaceRepository = workspaceRepository;
        this.itemService = itemService;
        this.reportService = reportService;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> suggestPlan(long userId, Map<String, Object> body) {
        if (body == null || body.keySet().stream().anyMatch(k -> !ALLOWED_PLAN_KEYS.contains(k))) {
            throw ApiException.badRequest("选题规划请求参数无效。");
        }
        int count = 3;
        if (body.containsKey("count") && body.get("count") != null) {
            if (!(body.get("count") instanceof Number num) || num.doubleValue() != Math.floor(num.doubleValue())) {
                throw ApiException.badRequest("生成数量须为 1 到 5 之间的整数。");
            }
            count = num.intValue();
            if (count < 1 || count > 5) {
                throw ApiException.badRequest("生成数量须为 1 到 5 之间的整数。");
            }
        }
        String focus = "";
        if (body.containsKey("focus") && body.get("focus") != null) {
            if (!(body.get("focus") instanceof String s) || s.trim().length() > 200 || s.indexOf('\0') >= 0) {
                throw ApiException.badRequest("选题范围陈述须为不超过 200 字的有效文本。");
            }
            focus = s;
        }
        boolean allowWeakEvidence = parseOptionalBoolean(body, "allowWeakEvidence", "allowWeakEvidence 必须是布尔值。");
        boolean unusedOnly = parseOptionalBoolean(body, "unusedOnly", "unusedOnly 必须是布尔值。");

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> stateSnapshot = workspaceRepository.loadState(userId);
        Map<String, Object> budget = itemService.calculateTimeBudget(userId);
        int remainingMinutes = budget.get("remainingMinutes") instanceof Number n ? n.intValue() : 120;

        int finalCount = count;
        String finalFocus = focus;
        Map<String, Object> result = executeGuardedWorkflow(userId, "生成选题建议", "planning", (llmConfig, traceId) -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("userId", userId);
            payload.put("syncDb", true);
            payload.put("llmConfig", llmConfig);
            Map<String, Object> embPayload = resolveEmbeddingPayloadSafe(userId);
            if (embPayload != null) {
                payload.put("embeddingConfig", embPayload);
            }
            payload.put("state", stateSnapshot);
            payload.put("remainingMinutes", remainingMinutes);
            payload.put("count", finalCount);
            payload.put("focus", finalFocus);
            payload.put("allowWeakEvidence", allowWeakEvidence);
            payload.put("unusedOnly", unusedOnly);
            return pythonWorkflowClient.runPlanWorkflow(payload, traceId);
        });

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("candidates", result.getOrDefault("candidates", List.of()));
        out.put("totalMinutes", result.getOrDefault("totalMinutes", 0));
        out.put("remainingMinutes", result.getOrDefault("remainingMinutes", remainingMinutes));
        out.put("reason", result.getOrDefault("reason", ""));
        out.put("overlapReport", result.getOrDefault("overlapReport", Map.of(
                "sourceOverlaps", List.of(),
                "coveredAvoided", List.of(),
                "hasDuplicateCandidates", false
        )));
        out.put("budget", budget);
        return out;
    }

    public Map<String, Object> evaluateIdea(long userId, Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求格式错误。");
        }
        Object idea = body.get("idea");
        if (!(idea instanceof String s) || s.trim().length() < 3 || s.trim().length() > 300) {
            throw ApiException.badRequest("请输入 3 到 300 字的灵感观点内容。");
        }

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> stateSnapshot = workspaceRepository.loadState(userId);

        Map<String, Object> result = executeGuardedWorkflow(userId, "评估新想法", "idea", (llmConfig, traceId) -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("userId", userId);
            payload.put("llmConfig", llmConfig);
            payload.put("state", stateSnapshot);
            payload.put("idea", idea);
            return pythonWorkflowClient.runEvaluateIdeaWorkflow(payload, traceId);
        });

        Map<String, Object> out = new LinkedHashMap<>(result);
        out.remove("usageRecords");
        return out;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> diagnosePerformance(long userId, Map<String, Object> body) {
        if (body == null || body.keySet().stream().anyMatch(k -> !ALLOWED_DIAGNOSE_KEYS.contains(k))) {
            throw ApiException.badRequest("AI 诊断请求参数无效。");
        }
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> reportSummary = reportService.getReport(userId);
        int measuredCount = reportSummary.get("measuredCount") instanceof Number n ? n.intValue() : 0;
        if (measuredCount < 1) {
            throw ApiException.badRequest("请先在「数据复盘」导入至少 1 条已发布数据，再发起 AI 诊断（本次未调用模型也未扣费）。");
        }

        Map<String, Object> stateSnapshot = workspaceRepository.loadState(userId);
        Object question = body.getOrDefault("question", "");
        Object trendHint = body.getOrDefault("trendHint", "");
        Object focus = body.getOrDefault("focus", "");

        Map<String, Object> diagnosis = executeGuardedWorkflow(userId, "AI 诊断", "diagnose", (llmConfig, traceId) -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("userId", userId);
            payload.put("syncDb", true);
            payload.put("llmConfig", llmConfig);
            Map<String, Object> embPayload = resolveEmbeddingPayloadSafe(userId);
            if (embPayload != null) {
                payload.put("embeddingConfig", embPayload);
            }
            payload.put("state", stateSnapshot);
            payload.put("question", question == null ? "" : question);
            payload.put("trendHint", trendHint == null ? "" : trendHint);
            payload.put("focus", focus == null ? "" : focus);
            return pythonWorkflowClient.runDiagnoseWorkflow(payload, traceId);
        });

        Map<String, Object> cleanDiagnosis = new LinkedHashMap<>(diagnosis);
        cleanDiagnosis.remove("usageRecords");

        Map<String, Object> updatedState = reportService.createDiagnosis(userId, cleanDiagnosis);
        Object savedRecord = null;
        if (updatedState.get("diagnoses") instanceof List<?> diagList && !diagList.isEmpty()) {
            savedRecord = diagList.get(0);
        }

        Map<String, Object> out = new LinkedHashMap<>(cleanDiagnosis);
        out.put("savedRecord", savedRecord);
        out.put("state", updatedState);
        return out;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> reviewItemWithAi(long userId, String itemId) {
        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> currentState = workspaceRepository.loadState(userId);
        Map<String, Object> item = findItemInState(currentState, itemId);
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        if ("published".equals(item.get("status"))) {
            throw ApiException.badRequest("已发布内容不可重新审核。");
        }

        // Run local rules first: if blockers exist, persist local review and skip AI at zero cost
        List<Map<String, Object>> localChecks = runLocalChecksForStateItem(currentState, item);
        boolean hasBlocker = localChecks.stream().anyMatch(c -> "blocker".equals(c.get("level")));
        int originalRevision = item.get("revision") instanceof Number n ? n.intValue() : 0;
        if (hasBlocker) {
            localChecks.add(Map.of(
                    "level", "warning",
                    "message", "由于存在待修复的本地阻断项，本次未发起 AI 对照核查（未产生费用）。"
            ));
            return persistReviewResult(
                    userId,
                    itemId,
                    originalRevision,
                    String.valueOf(item.getOrDefault("title", "")),
                    localChecks,
                    null
            );
        }

        String originalSourcesJson = ItemService.sourcesFingerprint(currentState.get("sources"), objectMapper);
        String originalProfileJson = writeJsonSafe(currentState.get("profile"));

        Map<String, Object> verifyResult = executeGuardedWorkflow(userId, "AI 对照核查", "studio", (llmConfig, traceId) -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("userId", userId);
            payload.put("llmConfig", llmConfig);
            payload.put("state", currentState);
            payload.put("item", item);
            return pythonWorkflowClient.runReviewVerifyWorkflow(payload, traceId);
        });

        // Anti-dirty-write check after LLM call
        Map<String, Object> latestState = workspaceRepository.loadState(userId);
        Map<String, Object> latestItem = findItemInState(latestState, itemId);
        int latestRev = latestItem != null && latestItem.get("revision") instanceof Number n ? n.intValue() : -1;
        if (latestItem == null
                || latestRev != originalRevision
                || "published".equals(latestItem.get("status"))
                || !ItemService.sourcesFingerprint(latestState.get("sources"), objectMapper).equals(originalSourcesJson)
                || !writeJsonSafe(latestState.get("profile")).equals(originalProfileJson)) {
            throw ApiException.conflict("核查期间内容或资料已变化，为保护你的修改，未写入核查结果；本次模型请求已发生。");
        }

        List<Map<String, Object>> mergedChecks = runLocalChecksForStateItem(latestState, latestItem);
        String customEventMsg = null;
        if (Boolean.TRUE.equals(verifyResult.get("skipped"))) {
            String reason = String.valueOf(verifyResult.getOrDefault("reason", "未找到可对照资料，本次未调用 AI。"));
            mergedChecks.add(Map.of("level", "warning", "message", reason));
        } else {
            mergedChecks.removeIf(c -> String.valueOf(c.getOrDefault("message", "")).contains("未调用 AI 核查"));
            String verdict = String.valueOf(verifyResult.getOrDefault("verdict", "issues_found"));
            String summary = String.valueOf(verifyResult.getOrDefault("summary", ""));
            mergedChecks.add(Map.of(
                    "level", "pass".equals(verdict) ? "pass" : "warning",
                    "message", "[AI 对照核查·结论] " + summary
            ));
            if (verifyResult.get("findings") instanceof List<?> findings) {
                for (Object fObj : findings) {
                    if (fObj instanceof Map<?, ?> fm) {
                        String lvl = "pass".equals(fm.get("level")) ? "pass" : "warning";
                        Object rawMsg = fm.get("message");
                        String msg = rawMsg == null ? "" : String.valueOf(rawMsg);
                        mergedChecks.add(Map.of("level", lvl, "message", "[AI 对照核查] " + msg));
                    }
                }
            }
            mergedChecks.add(Map.of(
                    "level", "warning",
                    "message", "已完成本地规则检查 + AI 对照资料核查（1 次模型请求）；AI 意见仅供参考，仍须由人工最终核实确认。"
            ));
            String verdictLabel = "pass".equals(verdict) ? "未见明显偏离" : "发现待核实疑点";
            customEventMsg = "「" + latestItem.get("title") + "」已完成本地规则 + AI 资料对照核查（结论：" + verdictLabel + "）。";
        }

        return persistReviewResult(
                userId,
                itemId,
                originalRevision,
                String.valueOf(latestItem.getOrDefault("title", "")),
                mergedChecks,
                customEventMsg
        );
    }

    public Map<String, Object> generateAiVideoStoryboard(long userId, String itemId, Map<String, Object> body) {
        Map<String, Object> input = body == null ? Map.of() : body;
        if (input.keySet().stream().anyMatch(k -> !ALLOWED_STORYBOARD_KEYS.contains(k))) {
            throw ApiException.badRequest("视频分镜请求参数无效。");
        }
        String aspectRatio = "16:9".equals(input.get("aspectRatio")) ? "16:9" : "9:16";

        workspaceRepository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> stateSnapshot = workspaceRepository.loadState(userId);
        Map<String, Object> item = findItemInState(stateSnapshot, itemId);
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        String itemBody = item.get("body") instanceof String s ? s : "";
        if (itemBody.trim().isEmpty()) {
            throw ApiException.badRequest("当前正文为空，请先写一点正文或 AI 起草后再生成视频分镜。");
        }

        Map<String, Object> result = executeGuardedWorkflow(userId, "视频分镜脚本", "studio", (llmConfig, traceId) -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("userId", userId);
            payload.put("llmConfig", llmConfig);
            payload.put("state", stateSnapshot);
            payload.put("item", item);
            payload.put("aspectRatio", aspectRatio);
            return pythonWorkflowClient.runVideoStoryboardWorkflow(payload, traceId);
        });

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("mode", "ai");
        out.put("aspectRatio", aspectRatio);
        out.put("scenes", result.getOrDefault("scenes", List.of()));
        out.put("provider", result.get("provider"));
        out.put("model", result.get("model"));
        return out;
    }

    /**
     * Core guardrail wrapper for all AI workflows:
     * 1. Resolve decrypted active provider credentials (never logged)
     * 2. Acquire Redisson per-user concurrency lock (409 on conflict)
     * 3. Atomic Redis Lua pre-deduction against Beijing daily limit
     * 4. Invoke Python LangGraph workflow with TraceId
     * 5. Settle actual usage in Redis + persist all usageRecords into ai_usage_logs (even on 422/error!)
     * 6. Always release Redisson lock in finally
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> executeGuardedWorkflow(
            long userId,
            String taskLabel,
            BiFunction<Map<String, Object>, String, Map<String, Object>> runner
    ) {
        return executeGuardedWorkflow(userId, taskLabel, AiConcurrencyLockService.inferPageFromTaskLabel(taskLabel), runner);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> executeGuardedWorkflow(
            long userId,
            String taskLabel,
            String page,
            BiFunction<Map<String, Object>, String, Map<String, Object>> runner
    ) {
        ConnectionService.ResolvedLlmConfig active = connectionService.resolveActiveLlmConfig(userId);
        ConnectionRepository.GuardSettingsRow guardSettings = connectionRepository.getOrCreateGuardSettings(userId);
        String dayKey = budgetService.currentDbDayKey();
        BigDecimal dbTodaySpent = connectionRepository.getTodaySpentCny(userId, dayKey);
        String traceId = currentTraceId();

        AiConcurrencyLockService.LockHandle lockHandle = lockService.tryAcquire(userId, taskLabel, page);
        AiDailyBudgetService.BudgetReservation reservation = null;
        try {
            reservation = budgetService.preDeduct(userId, guardSettings.dailyLimitCny(), dbTodaySpent);

            Map<String, Object> llmConfig = new LinkedHashMap<>();
            llmConfig.put("providerId", active.providerId());
            llmConfig.put("providerName", active.providerName());
            llmConfig.put("baseUrl", active.baseUrl());
            llmConfig.put("model", active.model());
            llmConfig.put("apiKey", active.apiKey() == null ? "" : active.apiKey());
            llmConfig.put("allowLocalHttp", properties.guard().allowLocalHttp());
            llmConfig.put("checkBalance", "DeepSeek".equals(active.providerId()));
            llmConfig.put("thinkingMode", active.thinkingMode() != null ? active.thinkingMode() : "default");
            llmConfig.put("thinkingDialect", active.thinkingDialect() != null ? active.thinkingDialect() : "none");
            llmConfig.put("apiProtocol", active.apiProtocol() != null ? active.apiProtocol() : "openai_chat");

            Map<String, Object> response = runner.apply(llmConfig, traceId);
            List<Map<String, Object>> usageRecords = extractUsageRecords(response);
            BigDecimal actualCny = persistAndSumUsage(userId, reservation.dbDayKey(), active, taskLabel, traceId, usageRecords);
            budgetService.settle(reservation, actualCny);
            reservation = null;
            return response;
        } catch (PythonWorkflowException ex) {
            BigDecimal actualCny = persistAndSumUsage(
                    userId,
                    reservation != null ? reservation.dbDayKey() : dayKey,
                    active,
                    taskLabel,
                    traceId,
                    ex.getUsageRecords()
            );
            if (reservation != null) {
                budgetService.settle(reservation, actualCny);
                reservation = null;
            }
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode(), ex.getDetails(), ex.getGap(), null);
        } catch (ApiException ex) {
            if (reservation != null) {
                budgetService.settle(reservation, BigDecimal.ZERO);
            }
            throw ex;
        } catch (RuntimeException ex) {
            if (reservation != null) {
                budgetService.settle(reservation, BigDecimal.ZERO);
            }
            throw ex;
        } finally {
            lockService.release(lockHandle);
        }
    }

    private BigDecimal persistAndSumUsage(
            long userId,
            String dayKey,
            ConnectionService.ResolvedLlmConfig active,
            String defaultTaskLabel,
            String traceId,
            List<Map<String, Object>> usageRecords
    ) {
        if (usageRecords == null || usageRecords.isEmpty()) {
            return BigDecimal.ZERO;
        }
        BigDecimal totalSuccessCny = BigDecimal.ZERO;
        for (Map<String, Object> rec : usageRecords) {
            if (rec == null) continue;
            String id = rec.get("requestId") instanceof String s && !s.isBlank() ? s : UUID.randomUUID().toString();
            String provider = rec.get("provider") instanceof String s && !s.isBlank() ? s : active.providerId();
            String model = rec.get("model") instanceof String s && !s.isBlank() ? s : active.model();
            String status = "success".equals(rec.get("status")) ? "success" : "failed";
            int promptTokens = toNonNegInt(rec.get("promptTokens"));
            int completionTokens = toNonNegInt(rec.get("completionTokens"));
            int totalTokens = toNonNegInt(rec.get("totalTokens"));
            if (totalTokens == 0 && (promptTokens > 0 || completionTokens > 0)) {
                totalTokens = promptTokens + completionTokens;
            }
            BigDecimal estCny = toBigDecimal(rec.get("estimatedCny")).setScale(6, RoundingMode.HALF_UP);
            String errMsg = rec.get("errorMessage") instanceof String s ? s : null;
            String label = rec.get("taskLabel") instanceof String s && !s.isBlank() ? s : defaultTaskLabel;
            Integer ttftMs = rec.get("ttftMs") instanceof Number n ? n.intValue() : null;
            Integer latencyMs = rec.get("latencyMs") instanceof Number n ? n.intValue() : null;

            connectionRepository.insertUsageLog(
                    userId,
                    id,
                    dayKey,
                    provider,
                    model,
                    status,
                    promptTokens,
                    completionTokens,
                    totalTokens,
                    estCny,
                    errMsg,
                    label,
                    traceId,
                    ttftMs,
                    latencyMs
            );
            boolean isEmbeddingLog = label != null && label.startsWith("embedding_");
            if (!isEmbeddingLog && "success".equals(status) && estCny.signum() > 0) {
                totalSuccessCny = totalSuccessCny.add(estCny);
            }
        }
        return totalSuccessCny;
    }

    private Map<String, Object> resolveEmbeddingPayloadSafe(long userId) {
        if (embeddingService == null) {
            return null;
        }
        try {
            return embeddingService.resolveInternalPayload(userId);
        } catch (Exception ex) {
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> runLocalChecksForStateItem(Map<String, Object> state, Map<String, Object> item) {
        Map<String, Object> profile = state.get("profile") instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        List<Map<String, Object>> sources = state.get("sources") instanceof List<?> l ? (List<Map<String, Object>>) l : List.of();
        List<String> boundIds = new ArrayList<>();
        if (item.get("sourceIds") instanceof List<?> sids) {
            for (Object s : sids) {
                if (s != null) boundIds.add(String.valueOf(s));
            }
        }
        Map<String, Object> aiMeta = item.get("ai") instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
        return new ArrayList<>(itemService.runLocalReviewChecks(
                String.valueOf(item.getOrDefault("title", "")),
                String.valueOf(item.getOrDefault("body", "")),
                boundIds,
                sources,
                profile,
                aiMeta
        ));
    }

    private Map<String, Object> persistReviewResult(
            long userId,
            String itemId,
            int revision,
            String title,
            List<Map<String, Object>> checks,
            String customEventMsg
    ) {
        Map<String, Object> review = new LinkedHashMap<>();
        review.put("revision", revision);
        review.put("checks", checks);
        review.put("createdAt", WorkspaceValidation.nowIso());

        int updated = workspaceRepository.updateItemReview(userId, itemId, revision, review);
        if (updated == 0) {
            throw ApiException.conflict("检查期间内容已被修改，请刷新后重新运行检查。");
        }
        long blockerCount = checks.stream().filter(c -> "blocker".equals(c.get("level"))).count();
        workspaceRepository.appendEvent(
                userId,
                "review",
                customEventMsg != null ? customEventMsg : ("「" + title + "」完成本地规则检查：" + blockerCount + " 个待修复项。")
        );
        return workspaceRepository.loadState(userId);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> findItemInState(Map<String, Object> state, String itemId) {
        if (state == null || !(state.get("items") instanceof List<?> items)) {
            return null;
        }
        for (Object obj : items) {
            if (obj instanceof Map<?, ?> m && itemId.equals(m.get("id"))) {
                return (Map<String, Object>) m;
            }
        }
        return null;
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> extractUsageRecords(Map<String, Object> response) {
        if (response == null || !(response.get("usageRecords") instanceof List<?> rawList)) {
            return List.of();
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Object obj : rawList) {
            if (obj instanceof Map<?, ?> m) {
                out.add((Map<String, Object>) m);
            }
        }
        return out;
    }

    private static boolean parseOptionalBoolean(Map<String, Object> body, String key, String errMsg) {
        if (!body.containsKey(key) || body.get(key) == null) {
            return false;
        }
        if (!(body.get(key) instanceof Boolean b)) {
            throw ApiException.badRequest(errMsg);
        }
        return b;
    }

    private String writeJsonSafe(Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (Exception ex) {
            return "";
        }
    }

    private static int toNonNegInt(Object val) {
        if (val instanceof Number n) {
            return Math.max(0, n.intValue());
        }
        return 0;
    }

    private static BigDecimal toBigDecimal(Object val) {
        if (val == null) return BigDecimal.ZERO;
        if (val instanceof BigDecimal bd) return bd;
        if (val instanceof Number n) return BigDecimal.valueOf(n.doubleValue());
        try {
            return new BigDecimal(val.toString());
        } catch (Exception ex) {
            return BigDecimal.ZERO;
        }
    }

    private static String currentTraceId() {
        String id = MDC.get("traceId");
        return (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
    }
}
