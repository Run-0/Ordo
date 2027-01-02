package com.ordo.modules.tts;

import com.ordo.common.ApiException;
import com.ordo.gateway.PythonWorkflowClient;
import com.ordo.gateway.PythonWorkflowException;
import com.ordo.guard.RedisRateLimiter;
import com.ordo.security.AuthPrincipal;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class TtsControllerTest {

    @Mock
    private PythonWorkflowClient pythonWorkflowClient;
    @Mock
    private RedisRateLimiter rateLimiter;

    private TtsController controller;
    private final AuthPrincipal principal = new AuthPrincipal(42L, "user@example.com", "User", "user", "jti-1", 9999999999L);

    @BeforeEach
    void setUp() {
        controller = new TtsController(pythonWorkflowClient, rateLimiter);
    }

    @Test
    void voicesProxiesToPython() {
        Map<String, Object> expected = Map.of("voices", List.of(Map.of("id", "zh-CN-XiaoxiaoNeural")));
        when(pythonWorkflowClient.getTtsVoices(anyString())).thenReturn(expected);

        Map<String, Object> res = controller.voices();
        assertEquals(expected, res);
    }

    @Test
    void synthesizeValidatesKeysAppliesRateLimitAndProxies() {
        ApiException badKey = assertThrows(ApiException.class, () ->
                controller.synthesize(principal, Map.of("text", "你好", "unknown", 1))
        );
        assertEquals(HttpStatus.BAD_REQUEST, badKey.getStatus());
        verifyNoInteractions(rateLimiter, pythonWorkflowClient);

        Map<String, Object> synthResp = Map.of("audioBase64", "SUQz", "mimeType", "audio/mpeg", "durationMs", 1200);
        when(pythonWorkflowClient.synthesizeTts(anyMap(), anyString())).thenReturn(synthResp);

        Map<String, Object> ok = controller.synthesize(principal, Map.of("text", "你好世界", "rate", 10));
        assertEquals("audio/mpeg", ok.get("mimeType"));
        verify(rateLimiter).consumeWindow(eq("tts"), eq("u:42"), eq(30), eq(60_000L), anyString());
    }

    @Test
    void synthesizePropagatesUpstreamServiceUnavailable() {
        when(pythonWorkflowClient.synthesizeTts(anyMap(), anyString()))
                .thenThrow(new PythonWorkflowException(HttpStatus.SERVICE_UNAVAILABLE, "配音超时", null, null, null, List.of()));

        ApiException ex = assertThrows(ApiException.class, () ->
                controller.synthesize(principal, Map.of("text", "超时测试"))
        );
        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, ex.getStatus());
    }

    @Test
    void synthesizeCachesNonZeroRateShortPreviewsAndEvictsFifoAtCapacity() {
        Map<String, Object> synthResp = Map.of("audioBase64", "SUQz", "mimeType", "audio/mpeg", "durationMs", 900);
        when(pythonWorkflowClient.synthesizeTts(anyMap(), anyString())).thenReturn(synthResp);

        // Same (voice, roundedRate, text) should hit cache without repeating rate limit or Python RPC
        Map<String, Object> first = controller.synthesize(principal, Map.of("text", "加速试听", "rate", 15));
        Map<String, Object> second = controller.synthesize(principal, Map.of("text", "  加速试听  ", "rate", "15.0"));
        assertEquals("SUQz", first.get("audioBase64"));
        assertEquals("SUQz", second.get("audioBase64"));
        verify(pythonWorkflowClient, times(1)).synthesizeTts(anyMap(), anyString());
        verify(rateLimiter, times(1)).consumeWindow(eq("tts"), eq("u:42"), eq(30), eq(60_000L), anyString());

        // Fill cache beyond 32 entries: eldest entry ("加速试听") should be evicted while newest stays cached
        for (int i = 0; i < TtsService.SHORT_CACHE_MAX; i++) {
            controller.synthesize(principal, Map.of("text", "条目" + i, "rate", 0));
        }
        // Newest entry ("条目31") must still be cached (no new RPC)
        controller.synthesize(principal, Map.of("text", "条目31", "rate", 0));
        verify(pythonWorkflowClient, times(1 + TtsService.SHORT_CACHE_MAX)).synthesizeTts(anyMap(), anyString());

        // Eldest entry ("加速试听") was evicted so it triggers a fresh RPC
        controller.synthesize(principal, Map.of("text", "加速试听", "rate", 15));
        verify(pythonWorkflowClient, times(2 + TtsService.SHORT_CACHE_MAX)).synthesizeTts(anyMap(), anyString());
    }
}
