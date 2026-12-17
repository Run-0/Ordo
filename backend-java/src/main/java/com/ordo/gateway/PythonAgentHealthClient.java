package com.ordo.gateway;

import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;

@Configuration
class WebClientConfig {

    @Bean
    WebClient pythonAgentWebClient(WebClient.Builder builder, OrdoProperties properties) {
        return builder
                .baseUrl(properties.pythonAgent().baseUrl())
                .build();
    }
}

@Component
public class PythonAgentHealthClient {

    public static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

    private final WebClient webClient;
    private final OrdoProperties properties;

    public PythonAgentHealthClient(WebClient pythonAgentWebClient, OrdoProperties properties) {
        this.webClient = pythonAgentWebClient;
        this.properties = properties;
    }

    public Map<String, Object> checkHealth(String traceId) {
        try {
            Map<String, Object> body = webClient.get()
                    .uri("/internal/health")
                    .header(INTERNAL_TOKEN_HEADER, properties.internalToken())
                    .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                    .retrieve()
                    .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
                    .timeout(Duration.ofMillis(properties.pythonAgent().timeoutMs()))
                    .block();

            boolean ok = body != null && Boolean.TRUE.equals(body.get("ok"));
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("ok", ok);
            result.put("status", ok ? "up" : "down");
            if (body != null) {
                result.put("service", body.get("service"));
                result.put("traceId", body.get("traceId"));
            }
            return result;
        } catch (Exception ex) {
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("ok", false);
            result.put("status", "down");
            result.put("error", ex.getMessage());
            return result;
        }
    }
}
