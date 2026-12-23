package com.ordo.gateway;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import java.time.Duration;
import java.util.List;
import java.util.Map;

@Component
public class PythonVideoClient {

    private static final Logger log = LoggerFactory.getLogger(PythonVideoClient.class);
    private static final int DEFAULT_TIMEOUT_MS = 240_000;
    private static final int PLAN_TIMEOUT_MS = 420_000;
    private static final int RENDER_TIMEOUT_MS = 900_000;
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};

    private final WebClient webClient;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    public PythonVideoClient(WebClient pythonAgentWebClient, OrdoProperties properties, ObjectMapper objectMapper) {
        this.webClient = pythonAgentWebClient;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> listBgmCatalog(String traceId) {
        return getJson("/internal/video/bgm/catalog", traceId, 10_000);
    }

    public Map<String, Object> analyzeBgm(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/bgm/analyze", payload, traceId, 30_000);
    }

    public Map<String, Object> compileStyle(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/styles/compile", payload, traceId, DEFAULT_TIMEOUT_MS);
    }

    public Map<String, Object> previewStyle(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/styles/preview", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> generateConcepts(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/concepts", payload, traceId, PLAN_TIMEOUT_MS);
    }

    public Map<String, Object> generateStoryboard(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/storyboard", payload, traceId, PLAN_TIMEOUT_MS);
    }

    public Map<String, Object> generatePropLibrary(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/projects/generate-props", payload, traceId, PLAN_TIMEOUT_MS);
    }

    public Map<String, Object> generateSceneCode(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/scenes/generate-code", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> vlmRefineScene(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/scenes/vlm-refine", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> refreshSceneTiming(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/scenes/refresh-timing", payload, traceId, 45_000);
    }

    public Map<String, Object> previewSceneOnly(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/scenes/preview-only", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> renderScene(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/scenes/render", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> muxProject(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/projects/mux", payload, traceId, RENDER_TIMEOUT_MS);
    }

    public Map<String, Object> previewMuxProject(Map<String, Object> payload, String traceId) {
        return postJson("/internal/video/projects/preview-mux", payload, traceId, DEFAULT_TIMEOUT_MS);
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
                    "视频渲染编排服务暂时不可用或超时，请稍后重试。",
                    "VIDEO_AGENT_UNAVAILABLE",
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
                        "已停止生成，原有画面已保留。",
                        "USER_CANCELLED",
                        null,
                        null,
                        List.of()
                );
            }
            throw new PythonWorkflowException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "视频渲染编排服务暂时不可用或超时，请稍后重试。",
                    "VIDEO_AGENT_UNAVAILABLE",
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
                    "视频编排服务返回格式无效。",
                    "INVALID_RESPONSE",
                    null,
                    null,
                    List.of()
            );
        }
    }

    private PythonWorkflowException toWorkflowException(WebClientResponseException ex) {
        HttpStatus status = HttpStatus.resolve(ex.getStatusCode().value());
        if (status == null) {
            status = HttpStatus.BAD_GATEWAY;
        }
        String message = "视频服务调用失败。";
        String code = "VIDEO_WORKFLOW_ERROR";
        List<Map<String, Object>> usageRecords = List.of();
        try {
            Map<String, Object> parsed = objectMapper.readValue(ex.getResponseBodyAsString(), MAP_TYPE);
            if (parsed.get("error") instanceof String err && !err.isBlank()) {
                message = err;
            } else if (parsed.get("detail") instanceof String detail && !detail.isBlank()) {
                message = detail;
            } else if (parsed.get("detail") instanceof List<?> detailList && !detailList.isEmpty()) {
                StringBuilder sb = new StringBuilder();
                for (Object item : detailList) {
                    if (item instanceof Map<?, ?> m && m.get("msg") != null) {
                        if (!sb.isEmpty()) sb.append("；");
                        if (m.get("loc") instanceof List<?> loc && !loc.isEmpty()) {
                            sb.append(loc.get(loc.size() - 1)).append(": ");
                        }
                        sb.append(m.get("msg"));
                    }
                }
                if (!sb.isEmpty()) {
                    message = sb.toString();
                }
            }
            if (parsed.get("code") instanceof String c && !c.isBlank()) {
                code = c;
            }
            if (parsed.get("usageRecords") instanceof List<?> list) {
                @SuppressWarnings("unchecked")
                List<Map<String, Object>> cast = (List<Map<String, Object>>) list;
                usageRecords = cast;
            }
        } catch (Exception ignored) {
        }
        log.warn("Python video RPC failed status={} code={} message={}", status.value(), code, message);
        return new PythonWorkflowException(status, message, code, null, null, usageRecords);
    }
}
