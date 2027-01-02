package com.ordo.modules.ai.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.modules.connection.service.EmbeddingService;
import org.slf4j.Logger;
import org.slf4j.MDC;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Shared stateless helpers for AI/video LLM payload assembly, usage log persistence,
 * embedding config lookup, and trace ID propagation.
 */
public final class AiUsageSupport {

    private AiUsageSupport() {
    }

    public static Map<String, Object> buildLlmConfigMap(
            ConnectionService.ResolvedLlmConfig active,
            boolean allowLocalHttp
    ) {
        Map<String, Object> cfg = new LinkedHashMap<>();
        cfg.put("providerId", active.providerId());
        cfg.put("providerName", active.providerName());
        cfg.put("baseUrl", active.baseUrl());
        cfg.put("model", active.model());
        cfg.put("apiKey", active.apiKey() != null ? active.apiKey() : "");
        cfg.put("allowLocalHttp", allowLocalHttp);
        cfg.put("checkBalance", "DeepSeek".equals(active.providerId()));
        cfg.put("thinkingMode", active.thinkingMode() != null ? active.thinkingMode() : "default");
        cfg.put("thinkingDialect", active.thinkingDialect() != null ? active.thinkingDialect() : "none");
        cfg.put("apiProtocol", active.apiProtocol() != null ? active.apiProtocol() : "openai_chat");
        return cfg;
    }

    public static Map<String, Object> buildLlmConfigMap(
            ConnectionService.ResolvedProviderCredential cred,
            String modelOverride,
            boolean allowLocalHttp
    ) {
        Map<String, Object> cfg = new LinkedHashMap<>();
        cfg.put("providerId", cred.providerId());
        cfg.put("providerName", cred.providerName());
        cfg.put("baseUrl", cred.baseUrl());
        cfg.put("model", modelOverride);
        cfg.put("apiKey", cred.apiKey() != null ? cred.apiKey() : "");
        cfg.put("allowLocalHttp", allowLocalHttp);
        cfg.put("checkBalance", "DeepSeek".equals(cred.providerId()));
        cfg.put("thinkingMode", cred.thinkingMode() != null ? cred.thinkingMode() : "default");
        cfg.put("thinkingDialect", cred.thinkingDialect() != null ? cred.thinkingDialect() : "none");
        cfg.put("apiProtocol", cred.apiProtocol() != null ? cred.apiProtocol() : "openai_chat");
        return cfg;
    }

    public static BigDecimal persistAndSumUsage(
            ConnectionRepository connectionRepository,
            long userId,
            String dayKey,
            ConnectionService.ResolvedLlmConfig active,
            String defaultTaskLabel,
            String traceId,
            List<Map<String, Object>> usageRecords
    ) {
        return persistAndSumUsage(
                connectionRepository,
                userId,
                dayKey,
                active,
                "vlm",
                "vlm",
                defaultTaskLabel,
                traceId,
                usageRecords
        );
    }

    public static BigDecimal persistAndSumUsage(
            ConnectionRepository connectionRepository,
            long userId,
            String dayKey,
            ConnectionService.ResolvedLlmConfig active,
            String defaultProviderFallback,
            String defaultModelFallback,
            String defaultTaskLabel,
            String traceId,
            List<Map<String, Object>> usageRecords
    ) {
        if (connectionRepository == null || usageRecords == null || usageRecords.isEmpty()) {
            return BigDecimal.ZERO;
        }
        String fallbackProvider = active != null
                ? active.providerId()
                : (defaultProviderFallback != null ? defaultProviderFallback : "unknown");
        String fallbackModel = active != null
                ? active.model()
                : (defaultModelFallback != null ? defaultModelFallback : "unknown");

        BigDecimal totalSuccessCny = BigDecimal.ZERO;
        for (Map<String, Object> rec : usageRecords) {
            if (rec == null) continue;
            String id = rec.get("requestId") instanceof String s && !s.isBlank() ? s : UUID.randomUUID().toString();
            String provider = rec.get("provider") instanceof String s && !s.isBlank() ? s : fallbackProvider;
            String model = rec.get("model") instanceof String s && !s.isBlank() ? s : fallbackModel;
            String status = "success".equals(rec.get("status")) ? "success" : "failed";
            int promptTokens = toNonNegInt(rec.get("promptTokens"));
            int completionTokens = toNonNegInt(rec.get("completionTokens"));
            int totalTokens = toNonNegInt(rec.get("totalTokens"));
            if (totalTokens == 0 && (promptTokens > 0 || completionTokens > 0)) {
                totalTokens = promptTokens + completionTokens;
            }
            BigDecimal estCny = toBigDecimal(rec.get("estimatedCny"))
                    .max(BigDecimal.ZERO)
                    .setScale(6, RoundingMode.HALF_UP);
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
            if (!isEmbeddingLog && estCny.signum() > 0) {
                totalSuccessCny = totalSuccessCny.add(estCny);
            }
        }
        return totalSuccessCny;
    }

    public static Map<String, Object> resolveEmbeddingPayloadSafe(
            EmbeddingService embeddingService,
            long userId,
            Logger log,
            String contextLabel
    ) {
        if (embeddingService == null) {
            return null;
        }
        try {
            return embeddingService.resolveInternalPayload(userId);
        } catch (Exception ex) {
            if (log != null) {
                log.warn("Failed to resolve embeddingConfig for {} userId={}, degrading to default: {}",
                        contextLabel, userId, ex.getMessage());
            }
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    public static List<Map<String, Object>> extractUsageRecords(Map<String, Object> payload) {
        if (payload == null || !(payload.get("usageRecords") instanceof List<?> rawList)) {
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

    @SuppressWarnings("unchecked")
    public static Map<String, Object> findItemInState(Map<String, Object> state, String itemId) {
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

    public static String writeJsonSafe(ObjectMapper objectMapper, Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (Exception ex) {
            return "";
        }
    }

    public static int toNonNegInt(Object val) {
        return val instanceof Number n ? Math.max(0, n.intValue()) : 0;
    }

    public static BigDecimal toBigDecimal(Object val) {
        if (val == null) return BigDecimal.ZERO;
        if (val instanceof BigDecimal bd) return bd;
        if (val instanceof Number n) return BigDecimal.valueOf(n.doubleValue());
        try {
            return new BigDecimal(val.toString().trim());
        } catch (Exception ex) {
            return BigDecimal.ZERO;
        }
    }

    public static String currentTraceId() {
        String id = MDC.get("traceId");
        return (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
    }
}
