package com.ordo.gateway;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;

@Component
public class PythonRagClient {

    private static final Logger log = LoggerFactory.getLogger(PythonRagClient.class);
    private static final int MIN_INDEX_TIMEOUT_MS = 120_000;
    private static final int PROBE_TIMEOUT_MS = 20_000;

    private final WebClient webClient;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    public PythonRagClient(WebClient pythonAgentWebClient, OrdoProperties properties, ObjectMapper objectMapper) {
        this.webClient = pythonAgentWebClient;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> indexSource(long userId, String sourceId, String traceId) {
        return indexSource(userId, sourceId, null, traceId);
    }

    public Map<String, Object> indexSource(
            long userId,
            String sourceId,
            Map<String, Object> embeddingConfig,
            String traceId
    ) {
        int timeoutMs = Math.max(properties.pythonAgent().timeoutMs(), MIN_INDEX_TIMEOUT_MS);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("userId", userId);
        body.put("sourceId", sourceId);
        if (embeddingConfig != null && !embeddingConfig.isEmpty()) {
            body.put("embeddingConfig", embeddingConfig);
        }
        try {
            return webClient.post()
                    .uri("/internal/rag/index-source")
                    .contentType(MediaType.APPLICATION_JSON)
                    .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                    .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                    .bodyValue(body)
                    .retrieve()
                    .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
                    .timeout(Duration.ofMillis(timeoutMs))
                    .block();
        } catch (WebClientResponseException ex) {
            String msg = extractErrorDetail(ex.getResponseBodyAsString());
            log.warn("Python RAG indexSource failed status={} userId={} sourceId={} detail={}",
                    ex.getStatusCode().value(), userId, sourceId, msg != null ? msg : ex.getStatusText());
            HttpStatus status = ex.getStatusCode().value() == 400
                    ? HttpStatus.BAD_REQUEST
                    : HttpStatus.BAD_GATEWAY;
            throw new ApiException(status, msg != null ? msg : "资料向量索引失败（HTTP " + ex.getStatusCode().value() + "），请稍后重试。");
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            log.warn("Python RAG indexSource transport failed userId={} sourceId={} errType={}",
                    userId, sourceId, ex.getClass().getSimpleName());
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "向量索引服务暂不可用或处理超时，将在检索时按需补建。");
        }
    }

    public Map<String, Object> probeEmbedding(Map<String, Object> embeddingConfig, String traceId) {
        int timeoutMs = Math.max(properties.pythonAgent().timeoutMs(), PROBE_TIMEOUT_MS);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("embeddingConfig", embeddingConfig);
        try {
            return webClient.post()
                    .uri("/internal/rag/probe-embedding")
                    .contentType(MediaType.APPLICATION_JSON)
                    .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                    .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                    .bodyValue(body)
                    .retrieve()
                    .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
                    .timeout(Duration.ofMillis(timeoutMs))
                    .block();
        } catch (WebClientResponseException ex) {
            String msg = extractErrorDetail(ex.getResponseBodyAsString());
            HttpStatus status = ex.getStatusCode().value() == 400
                    ? HttpStatus.BAD_REQUEST
                    : HttpStatus.BAD_GATEWAY;
            throw new ApiException(status, msg != null ? msg : "嵌入模型连通性测试失败，请检查渠道密钥与模型名称。");
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "向量检索服务暂不可用或探活超时，未覆盖原有配置。");
        }
    }

    private String extractErrorDetail(String rawBody) {
        if (rawBody == null || rawBody.isBlank()) {
            return null;
        }
        try {
            JsonNode root = objectMapper.readTree(rawBody);
            String detail = root.path("detail").asText("").trim();
            if (!detail.isEmpty()) return detail;
            String err = root.path("error").asText("").trim();
            if (!err.isEmpty()) return err;
        } catch (Exception ignored) {
            // fall through
        }
        return null;
    }
}
