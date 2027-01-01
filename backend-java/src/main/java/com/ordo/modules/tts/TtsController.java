package com.ordo.modules.tts;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.RedisRateLimiter;
import com.ordo.security.AuthPrincipal;
import org.slf4j.MDC;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@RestController
@RequestMapping("/api/tts")
public class TtsController {

    private static final Set<String> ALLOWED_SYNTH_KEYS = Set.of("text", "voice", "rate");
    private static final int TTS_LIMIT_PER_MINUTE = 30;
    private static final long TTS_WINDOW_MS = 60_000L;
    private static final int PREVIEW_CACHE_MAX = 32;

    private final PythonWorkflowClient pythonWorkflowClient;
    private final RedisRateLimiter rateLimiter;
    private final Map<String, Map<String, Object>> shortPreviewCache = new ConcurrentHashMap<>();

    public TtsController(PythonWorkflowClient pythonWorkflowClient, RedisRateLimiter rateLimiter) {
        this.pythonWorkflowClient = pythonWorkflowClient;
        this.rateLimiter = rateLimiter;
    }

    @GetMapping("/voices")
    public Map<String, Object> voices() {
        try {
            return pythonWorkflowClient.getTtsVoices(currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
    }

    @PostMapping("/synthesize")
    public Map<String, Object> synthesize(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body == null || body.keySet().stream().anyMatch(k -> !ALLOWED_SYNTH_KEYS.contains(k))) {
            throw ApiException.badRequest("语音合成参数无效。");
        }
        Map<String, Object> payload = new LinkedHashMap<>();
        String textStr = body.get("text") instanceof String s ? s.trim() : "";
        String voiceStr = body.get("voice") instanceof String s && !s.isBlank() ? s.trim() : "zh-CN-XiaoxiaoNeural";
        Object rateVal = body.getOrDefault("rate", 0);
        payload.put("text", body.getOrDefault("text", ""));
        payload.put("voice", voiceStr);
        payload.put("rate", rateVal);

        String cacheKey = (!textStr.isEmpty() && textStr.length() <= 80 && "0".equals(String.valueOf(rateVal)))
                ? (voiceStr + "::" + textStr)
                : "";
        if (!cacheKey.isEmpty()) {
            Map<String, Object> cached = shortPreviewCache.get(cacheKey);
            if (cached != null) {
                return cached;
            }
        }

        rateLimiter.consumeWindow(
                "tts",
                "u:" + principal.userId(),
                TTS_LIMIT_PER_MINUTE,
                TTS_WINDOW_MS,
                "语音合成请求过于频繁"
        );

        try {
            Map<String, Object> result = pythonWorkflowClient.synthesizeTts(payload, currentTraceId());
            if (!cacheKey.isEmpty() && result != null && result.get("audioBase64") instanceof String b64 && !b64.isBlank()) {
                if (shortPreviewCache.size() >= PREVIEW_CACHE_MAX) {
                    shortPreviewCache.clear();
                }
                shortPreviewCache.put(cacheKey, result);
            }
            return result;
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
    }

    private static String currentTraceId() {
        String id = MDC.get("traceId");
        return (id == null || id.isBlank()) ? UUID.randomUUID().toString() : id;
    }
}
