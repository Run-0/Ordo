package com.ordo.modules.tts;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.RedisRateLimiter;
import com.ordo.modules.ai.service.AiUsageSupport;
import org.springframework.stereotype.Service;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * TTS business service: parameter validation, per-user rate limiting,
 * Python Edge-TTS RPC proxy, and bounded FIFO short-preview cache aligned with Python semantics
 * ((voice, roundedRate, trimmedText), text len <= 80, max 32 entries).
 */
@Service
public class TtsService {

    static final Set<String> ALLOWED_SYNTH_KEYS = Set.of("text", "voice", "rate");
    static final String DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural";
    static final int TTS_LIMIT_PER_MINUTE = 30;
    static final long TTS_WINDOW_MS = 60_000L;
    static final int SHORT_CACHE_MAX = 32;
    static final int SHORT_CACHE_MAX_TEXT_LEN = 80;

    private final PythonWorkflowClient pythonWorkflowClient;
    private final RedisRateLimiter rateLimiter;
    private final Map<String, Map<String, Object>> shortPreviewCache = Collections.synchronizedMap(
            new LinkedHashMap<>(48, 0.75f, false) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, Map<String, Object>> eldest) {
                    return size() > SHORT_CACHE_MAX;
                }
            }
    );

    public TtsService(PythonWorkflowClient pythonWorkflowClient, RedisRateLimiter rateLimiter) {
        this.pythonWorkflowClient = pythonWorkflowClient;
        this.rateLimiter = rateLimiter;
    }

    public Map<String, Object> listVoices() {
        try {
            return pythonWorkflowClient.getTtsVoices(AiUsageSupport.currentTraceId());
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
    }

    public Map<String, Object> synthesize(long userId, Map<String, Object> body) {
        if (body == null || body.keySet().stream().anyMatch(k -> !ALLOWED_SYNTH_KEYS.contains(k))) {
            throw ApiException.badRequest("语音合成参数无效。");
        }

        String textStr = body.get("text") instanceof String s ? s.trim() : "";
        String voiceStr = body.get("voice") instanceof String s && !s.isBlank() ? s.trim() : DEFAULT_VOICE;
        Object rateVal = body.getOrDefault("rate", 0);
        int normalizedRate = parseNormalizedRate(rateVal);

        String cacheKey = (!textStr.isEmpty() && textStr.length() <= SHORT_CACHE_MAX_TEXT_LEN)
                ? (voiceStr + "::" + normalizedRate + "::" + textStr)
                : "";
        if (!cacheKey.isEmpty()) {
            Map<String, Object> cached = shortPreviewCache.get(cacheKey);
            if (cached != null) {
                return new LinkedHashMap<>(cached);
            }
        }

        rateLimiter.consumeWindow(
                "tts",
                "u:" + userId,
                TTS_LIMIT_PER_MINUTE,
                TTS_WINDOW_MS,
                "语音合成请求过于频繁"
        );

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("text", body.getOrDefault("text", ""));
        payload.put("voice", voiceStr);
        payload.put("rate", rateVal);

        try {
            Map<String, Object> result = pythonWorkflowClient.synthesizeTts(payload, AiUsageSupport.currentTraceId());
            if (!cacheKey.isEmpty() && result != null && result.get("audioBase64") instanceof String b64 && !b64.isBlank()) {
                shortPreviewCache.put(cacheKey, Collections.unmodifiableMap(new LinkedHashMap<>(result)));
            }
            return result;
        } catch (PythonWorkflowException ex) {
            throw new ApiException(ex.getStatus(), ex.getMessage(), ex.getCode());
        }
    }

    static int parseNormalizedRate(Object rateVal) {
        if (rateVal == null || rateVal instanceof Boolean) {
            return 0;
        }
        if (rateVal instanceof Number n) {
            return (int) Math.round(n.doubleValue());
        }
        try {
            return (int) Math.round(Double.parseDouble(String.valueOf(rateVal).trim()));
        } catch (Exception ex) {
            return 0;
        }
    }
}
