package com.ordo.security;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class JwtAndPasswordServiceTest {

    @Test
    void passwordNormalizationStrengthAndHashing() {
        PasswordService svc = new PasswordService();
        assertThat(svc.normalizeEmail("  Creator@Example.COM ")).isEqualTo("creator@example.com");
        assertThatThrownBy(() -> svc.normalizeEmail("not-an-email"))
                .isInstanceOf(ApiException.class);
        assertThatThrownBy(() -> svc.validatePasswordStrength("short", "密码"))
                .isInstanceOf(ApiException.class);

        String hash = svc.hashPassword("OrdoPass2026!");
        assertThat(svc.verifyPassword("OrdoPass2026!", hash)).isTrue();
        assertThat(svc.verifyPassword("WrongPass2026!", hash)).isFalse();
    }

    @Test
    void jwtIssueParseAndBlacklist() {
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        @SuppressWarnings("unchecked")
        ValueOperations<String, String> valOps = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(valOps);

        OrdoProperties props = new OrdoProperties("tok", null, null, null, null);
        JwtTokenService jwt = new JwtTokenService(props, redis);

        String token = jwt.issueAccessToken(42L, "user", 3, "a@b.com", "Alice");
        Optional<JwtTokenService.ParsedAccessToken> parsed = jwt.parseAccessToken(token);
        assertThat(parsed).isPresent();
        assertThat(parsed.get().userId()).isEqualTo(42L);
        assertThat(parsed.get().tokenVersion()).isEqualTo(3);
        assertThat(parsed.get().role()).isEqualTo("user");

        // Tampered token rejected
        assertThat(jwt.parseAccessToken(token + "tamper")).isEmpty();

        // Blacklist writes auth:bl:{jti}
        jwt.blacklistToken(parsed.get().jti(), parsed.get().expEpochSeconds());
        verify(valOps).set(eq("auth:bl:" + parsed.get().jti()), eq("1"), any(Duration.class));
    }
}
