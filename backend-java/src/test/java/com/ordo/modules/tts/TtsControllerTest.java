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
}
