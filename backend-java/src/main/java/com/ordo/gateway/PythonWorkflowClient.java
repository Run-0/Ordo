package com.ordo.gateway;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientResponseException;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeoutException;

@Component
public class PythonWorkflowClient {

    private static final int TTS_TIMEOUT_MS = 25_000;
    private static final int WORKFLOW_TIMEOUT_MS = 130_000;
    private static final int STREAM_TIMEOUT_MS = 155_000;
    private static final int STREAM_IDLE_TIMEOUT_MS = 90_000;
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private static final ParameterizedTypeReference<ServerSentEvent<String>> SSE_TYPE =
            new ParameterizedTypeReference<>() {};

    private final WebClient webClient;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    public PythonWorkflowClient(WebClient pythonAgentWebClient, OrdoProperties properties, ObjectMapper objectMapper) {
        this.webClient = pythonAgentWebClient;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> getTtsVoices(String traceId) {
        return getJson("/internal/tts/voices", traceId, Math.max(properties.pythonAgent().timeoutMs(), 10_000));
    }

    public Map<String, Object> synthesizeTts(Map<String, Object> payload, String traceId) {
        return postJson("/internal/tts/synthesize", payload, traceId, TTS_TIMEOUT_MS);
    }

    public Map<String, Object> runPlanWorkflow(Map<String, Object> payload, String traceId) {
        return postJson("/internal/workflows/plan", payload, traceId, WORKFLOW_TIMEOUT_MS);
    }

    public Map<String, Object> runEvaluateIdeaWorkflow(Map<String, Object> payload, String traceId) {
        return postJson("/internal/workflows/evaluate-idea", payload, traceId, WORKFLOW_TIMEOUT_MS);
    }

    public Map<String, Object> runReviewVerifyWorkflow(Map<String, Object> payload, String traceId) {
        return postJson("/internal/workflows/review-verify", payload, traceId, WORKFLOW_TIMEOUT_MS);
    }

    public Map<String, Object> runDiagnoseWorkflow(Map<String, Object> payload, String traceId) {
        return postJson("/internal/workflows/diagnose", payload, traceId, WORKFLOW_TIMEOUT_MS);
    }

    public Map<String, Object> runVideoStoryboardWorkflow(Map<String, Object> payload, String traceId) {
        return postJson("/internal/workflows/video-storyboard", payload, traceId, WORKFLOW_TIMEOUT_MS);
    }

    public Flux<ServerSentEvent<String>> streamDraftWorkflow(Map<String, Object> payload, String traceId) {
        return postSse("/internal/workflows/draft-stream", payload, traceId, STREAM_TIMEOUT_MS);
    }

    public Flux<ServerSentEvent<String>> streamRefineWorkflow(Map<String, Object> payload, String traceId) {
        return postSse("/internal/workflows/refine-stream", payload, traceId, STREAM_TIMEOUT_MS);
    }

    private Flux<ServerSentEvent<String>> postSse(String uri, Map<String, Object> payload, String traceId, int timeoutMs) {
        Flux<ServerSentEvent<String>> source = webClient.post()
                .uri(uri)
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                .bodyValue(payload)
                .retrieve()
                .bodyToFlux(SSE_TYPE);
        Duration totalDeadline = Duration.ofMillis(timeoutMs);
        Duration idleTimeout = Duration.ofMillis(Math.min(timeoutMs, STREAM_IDLE_TIMEOUT_MS));
        return applyStreamDeadlines(source, idleTimeout, totalDeadline);
    }

    static Flux<ServerSentEvent<String>> applyStreamDeadlines(
            Flux<ServerSentEvent<String>> source,
            Duration idleTimeout,
            Duration totalDeadline
    ) {
        return Flux.defer(() -> {
            Mono<ServerSentEvent<String>> deadlineError = Mono.delay(totalDeadline)
                    .then(Mono.error(new TimeoutException("SSE stream exceeded total deadline of " + totalDeadline.toMillis() + "ms")));
            return source
                    .timeout(idleTimeout)
                    .takeUntilOther(deadlineError);
        });
    }

    private Map<String, Object> getJson(String uri, String traceId, int timeoutMs) {
        try {
            String raw = webClient.get()
                    .uri(uri)
                    .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                    .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                    .retrieve()
                    .bodyToMono(String.class)
                    .timeout(Duration.ofMillis(timeoutMs))
                    .block();
            return parseObject(raw);
        } catch (WebClientResponseException ex) {
            throw toWorkflowException(ex);
        } catch (PythonWorkflowException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new PythonWorkflowException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "AI 智能体服务暂时不可用或响应超时，请稍后重试。",
                    "AGENT_UNAVAILABLE",
                    null,
                    null,
                    List.of()
            );
        }
    }

    private Map<String, Object> postJson(String uri, Map<String, Object> payload, String traceId, int timeoutMs) {
        try {
            String raw = webClient.post()
                    .uri(uri)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header(PythonAgentHealthClient.INTERNAL_TOKEN_HEADER, properties.internalToken())
                    .header(TraceIdFilter.TRACE_ID_HEADER, traceId)
                    .bodyValue(payload)
                    .retrieve()
                    .bodyToMono(String.class)
                    .timeout(Duration.ofMillis(timeoutMs))
                    .block();
            return parseObject(raw);
        } catch (WebClientResponseException ex) {
            throw toWorkflowException(ex);
        } catch (PythonWorkflowException ex) {
            throw ex;
        } catch (Exception ex) {
            if (isInterruptedError(ex)) {
                throw new PythonWorkflowException(
                        HttpStatus.REQUEST_TIMEOUT,
                        "已停止生成，原有内容已保留。",
                        "USER_CANCELLED",
                        null,
                        null,
                        List.of()
                );
            }
            throw new PythonWorkflowException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "AI 智能体服务暂时不可用或响应超时，请稍后重试。",
                    "AGENT_UNAVAILABLE",
                    null,
                    null,
                    List.of()
            );
        }
    }

    private static boolean isInterruptedError(Throwable ex) {
        boolean interrupted = Thread.interrupted();
        Throwable cur = ex;
        while (cur != null) {
            if (cur instanceof InterruptedException || cur instanceof java.util.concurrent.CancellationException) {
                return true;
            }
            cur = cur.getCause();
        }
        return interrupted;
    }

    private Map<String, Object> parseObject(String raw) {
        if (raw == null || raw.isBlank()) {
            return Map.of();
        }
        try {
            return objectMapper.readValue(raw, MAP_TYPE);
        } catch (Exception ex) {
            throw new PythonWorkflowException(
                    HttpStatus.BAD_GATEWAY,
                    "AI 智能体返回结果格式无效。",
                    "INVALID_AGENT_RESPONSE",
                    null,
                    null,
                    List.of()
            );
        }
    }

    @SuppressWarnings("unchecked")
    private PythonWorkflowException toWorkflowException(WebClientResponseException ex) {
        HttpStatus status = HttpStatus.resolve(ex.getStatusCode().value());
        if (status == null) {
            status = HttpStatus.BAD_GATEWAY;
        }
        String raw = ex.getResponseBodyAsString();
        String message = "AI 智能体调用失败（HTTP " + ex.getStatusCode().value() + "）。";
        String code = null;
        Map<String, Object> gap = null;
        Map<String, Object> details = null;
        List<Map<String, Object>> usageRecords = List.of();

        if (raw != null && !raw.isBlank()) {
            try {
                Map<String, Object> body = objectMapper.readValue(raw, MAP_TYPE);
                if (body.get("error") instanceof String errStr && !errStr.isBlank()) {
                    message = errStr;
                } else if (body.get("detail") instanceof String detStr && !detStr.isBlank()) {
                    message = detStr;
                }
                if (body.get("code") instanceof String c && !c.isBlank()) {
                    code = c;
                }
                if (body.get("gap") instanceof Map<?, ?> g) {
                    gap = (Map<String, Object>) g;
                }
                if (body.get("details") instanceof Map<?, ?> d) {
                    details = (Map<String, Object>) d;
                }
                if (body.get("usageRecords") instanceof List<?> rawList) {
                    List<Map<String, Object>> parsed = new ArrayList<>();
                    for (Object item : rawList) {
                        if (item instanceof Map<?, ?> m) {
                            parsed.add((Map<String, Object>) m);
                        }
                    }
                    usageRecords = parsed;
                }
            } catch (Exception ignored) {
                // Keep default HTTP message
            }
        }
        return new PythonWorkflowException(status, message, code, gap, details, usageRecords);
    }
}
