package com.ordo.security;

import com.ordo.common.OrdoProperties;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.Instant;
import java.util.Date;
import java.util.Optional;
import java.util.UUID;

@Component
public class JwtTokenService {

    private static final String BLACKLIST_PREFIX = "auth:bl:";

    private final SecretKey signingKey;
    private final int accessTtlSeconds;
    private final StringRedisTemplate redisTemplate;

    public JwtTokenService(OrdoProperties properties, StringRedisTemplate redisTemplate) {
        this.signingKey = buildSecretKey(properties.auth().jwtSecret());
        this.accessTtlSeconds = Math.max(60, properties.auth().accessTtlSeconds());
        this.redisTemplate = redisTemplate;
    }

    private static SecretKey buildSecretKey(String rawSecret) {
        byte[] bytes = rawSecret == null ? new byte[0] : rawSecret.getBytes(StandardCharsets.UTF_8);
        if (bytes.length < 32) {
            try {
                bytes = MessageDigest.getInstance("SHA-256").digest(bytes);
            } catch (NoSuchAlgorithmException ex) {
                throw new IllegalStateException("SHA-256 unavailable", ex);
            }
        }
        return Keys.hmacShaKeyFor(bytes);
    }

    public String issueAccessToken(Long userId, String role, int tokenVersion, String email, String displayName) {
        Instant now = Instant.now();
        Instant exp = now.plusSeconds(accessTtlSeconds);
        String jti = UUID.randomUUID().toString();
        return Jwts.builder()
                .subject(String.valueOf(userId))
                .id(jti)
                .claim("role", role)
                .claim("ver", tokenVersion)
                .claim("email", email)
                .claim("name", displayName)
                .issuedAt(Date.from(now))
                .expiration(Date.from(exp))
                .signWith(signingKey, Jwts.SIG.HS256)
                .compact();
    }

    public Optional<ParsedAccessToken> parseAccessToken(String token) {
        if (token == null || token.isBlank()) {
            return Optional.empty();
        }
        try {
            Claims claims = Jwts.parser()
                    .verifyWith(signingKey)
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();

            long userId = Long.parseLong(claims.getSubject());
            if (userId <= 0) {
                return Optional.empty();
            }
            String jti = claims.getId();
            String role = claims.get("role", String.class);
            Integer ver = claims.get("ver", Integer.class);
            Date exp = claims.getExpiration();
            if (jti == null || ver == null || exp == null) {
                return Optional.empty();
            }
            return Optional.of(new ParsedAccessToken(userId, jti, role, ver, exp.toInstant().getEpochSecond()));
        } catch (JwtException | IllegalArgumentException ex) {
            return Optional.empty();
        }
    }

    public void blacklistToken(String jti, long expEpochSeconds) {
        if (jti == null || jti.isBlank()) {
            return;
        }
        long remainingSec = expEpochSeconds - Instant.now().getEpochSecond();
        if (remainingSec > 0) {
            redisTemplate.opsForValue().set(BLACKLIST_PREFIX + jti, "1", Duration.ofSeconds(remainingSec));
        }
    }

    public boolean isBlacklisted(String jti) {
        if (jti == null || jti.isBlank()) {
            return false;
        }
        return Boolean.TRUE.equals(redisTemplate.hasKey(BLACKLIST_PREFIX + jti));
    }

    public int getAccessTtlSeconds() {
        return accessTtlSeconds;
    }

    public record ParsedAccessToken(
            long userId,
            String jti,
            String role,
            int tokenVersion,
            long expEpochSeconds
    ) {
    }
}
