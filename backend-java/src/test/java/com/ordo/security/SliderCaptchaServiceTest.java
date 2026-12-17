package com.ordo.security;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.guard.RedisRateLimiter;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.HashOperations;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class SliderCaptchaServiceTest {

    private Map<String, Map<Object, Object>> hashStore;
    private Map<String, String> valueStore;
    private SliderCaptchaService captchaService;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        hashStore = new ConcurrentHashMap<>();
        valueStore = new ConcurrentHashMap<>();

        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        HashOperations<String, Object, Object> hashOps = mock(HashOperations.class);
        ValueOperations<String, String> valOps = mock(ValueOperations.class);
        RedisRateLimiter rateLimiter = mock(RedisRateLimiter.class);

        when(redis.opsForHash()).thenReturn(hashOps);
        when(redis.opsForValue()).thenReturn(valOps);

        doAnswer(inv -> {
            String key = inv.getArgument(0);
            Map<Object, Object> m = inv.getArgument(1);
            hashStore.put(key, new HashMap<>(m));
            return null;
        }).when(hashOps).putAll(anyString(), anyMap());

        when(hashOps.entries(anyString())).thenAnswer(inv -> hashStore.getOrDefault(inv.getArgument(0), Map.of()));
        when(hashOps.increment(anyString(), any(), anyLong())).thenAnswer(inv -> {
            String key = inv.getArgument(0);
            Object field = inv.getArgument(1);
            long delta = inv.getArgument(2);
            Map<Object, Object> m = hashStore.get(key);
            long next = Long.parseLong(String.valueOf(m.get(field))) + delta;
            m.put(field, String.valueOf(next));
            return next;
        });

        doAnswer(inv -> {
            valueStore.put(inv.getArgument(0), inv.getArgument(1));
            return null;
        }).when(valOps).set(anyString(), anyString(), any(Duration.class));

        when(valOps.getAndDelete(anyString())).thenAnswer(inv -> valueStore.remove(inv.getArgument(0)));
        when(redis.delete(anyString())).thenAnswer(inv -> {
            String k = inv.getArgument(0);
            boolean removed = hashStore.remove(k) != null || valueStore.remove(k) != null;
            return removed;
        });

        OrdoProperties props = new OrdoProperties("tok", null, null, null, null);
        captchaService = new SliderCaptchaService(redis, rateLimiter, props);
    }

    private List<List<Double>> validTrail(double targetX) {
        return List.of(
                List.of(2.0, 0.0, 0.0),
                List.of(targetX * 0.25, 1.0, 120.0),
                List.of(targetX * 0.55, -1.0, 260.0),
                List.of(targetX * 0.85, 0.5, 420.0),
                List.of(targetX, 0.0, 560.0)
        );
    }

    @Test
    void createVerifyAndConsumeSingleUseToken() {
        Map<String, Object> ch = captchaService.createChallenge("127.0.0.1");
        String cid = (String) ch.get("challengeId");
        assertThat((String) ch.get("bgImage")).startsWith("data:image/svg+xml;base64,");
        assertThat((String) ch.get("pieceImage")).startsWith("data:image/svg+xml;base64,");

        Map<String, Object> target = captchaService.peekChallengeTarget(cid);
        int targetX = (int) target.get("targetX");

        // Within tolerance (+4px)
        double offset = targetX + 4.0;
        Map<String, Object> verified = captchaService.verifyChallenge("127.0.0.1", cid, offset, 580.0, validTrail(offset));
        assertThat(verified.get("ok")).isEqualTo(true);
        String token = (String) verified.get("captchaToken");
        assertThat(token).contains(".");

        // Single-use consume succeeds once
        captchaService.consumeToken("127.0.0.1", token);

        // Second consume fails
        assertThatThrownBy(() -> captchaService.consumeToken("127.0.0.1", token))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("已过期或已使用");
    }

    @Test
    void threeMismatchesExhaustChallengeAndRequestRefresh() {
        Map<String, Object> ch = captchaService.createChallenge("10.0.0.1");
        String cid = (String) ch.get("challengeId");

        for (int i = 0; i < 2; i++) {
            assertThatThrownBy(() -> captchaService.verifyChallenge("10.0.0.1", cid, 10.0, 500.0, validTrail(10.0)))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getCode())
                    .isEqualTo("CAPTCHA_MISMATCH");
        }
        assertThatThrownBy(() -> captchaService.verifyChallenge("10.0.0.1", cid, 10.0, 500.0, validTrail(10.0)))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getCode())
                .isEqualTo("CAPTCHA_REFRESH");
        assertThat(captchaService.peekChallengeTarget(cid)).isNull();
    }

    @Test
    void rejectsBotTrailTooFast() {
        Map<String, Object> ch = captchaService.createChallenge("127.0.0.1");
        String cid = (String) ch.get("challengeId");
        int targetX = (int) captchaService.peekChallengeTarget(cid).get("targetX");

        assertThatThrownBy(() -> captchaService.verifyChallenge("127.0.0.1", cid, (double) targetX, 50.0, validTrail(targetX)))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getCode())
                .isEqualTo("CAPTCHA_MISMATCH");
    }
}
