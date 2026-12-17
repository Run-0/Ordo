package com.ordo.gateway;

import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

import java.time.Duration;
import java.util.Map;

@Component
public class PythonRagClient {

    private static final int MIN_INDEX_TIMEOUT_MS = 15_000;

    private final WebClient webClient;
    private final OrdoProperties properties;

    public PythonRagClient(WebClient pythonAgentWebClient, OrdoProperties properties) {
        this.webClient = pythonAgentWebClient;
        this.properties = properties;
    }

    public Map<String, Object> indexSource(long userId, String sourceId, String traceId) {
        int timeoutMs = Math.max(properties.pythonAgent().timeoutMs(), MIN_INDEX_TIMEOUT_MS);
        return webClient.post()
                .uri("/internal/rag/index-source")
                .contentType(MediaType.APPLICATION_JSON)
                .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                .bodyValue(Map.of("userId", userId, "sourceId", sourceId))
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
                .timeout(Duration.ofMillis(timeoutMs))
                .block();
    }
}
