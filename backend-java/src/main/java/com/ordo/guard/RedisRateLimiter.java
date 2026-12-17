package com.ordo.guard;

import com.ordo.common.ApiException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.List;
import java.util.UUID;

@Component
public class RedisRateLimiter {

    private static final DefaultRedisScript<List> SLIDING_WINDOW_SCRIPT = createSlidingWindowScript();

    private final StringRedisTemplate redisTemplate;

    public RedisRateLimiter(StringRedisTemplate redisTemplate) {
        this.redisTemplate = redisTemplate;
    }

    private static DefaultRedisScript<List> createSlidingWindowScript() {
        DefaultRedisScript<List> script = new DefaultRedisScript<>();
        script.setResultType(List.class);
        script.setScriptText("""
                local key = KEYS[1]
                local nowMs = tonumber(ARGV[1])
                local windowMs = tonumber(ARGV[2])
                local limit = tonumber(ARGV[3])
                local member = ARGV[4]

                redis.call('ZREMRANGEBYSCORE', key, '-inf', nowMs - windowMs)
                local count = redis.call('ZCARD', key)
                if count >= limit then
                    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
                    local retryMs = windowMs
                    if oldest and #oldest >= 2 then
                        retryMs = math.max(1000, (tonumber(oldest[2]) + windowMs) - nowMs)
                    end
                    return {0, math.ceil(retryMs / 1000)}
                end

                redis.call('ZADD', key, nowMs, member)
                redis.call('PEXPIRE', key, windowMs + 1000)
                return {1, 0}
                """);
        return script;
    }

    public void consumeWindow(String scope, String subject, int limit, long windowMs, String baseMessage) {
        String key = "rl:" + scope + ":" + subject;
        long nowMs = System.currentTimeMillis();
        String member = nowMs + ":" + UUID.randomUUID();

        @SuppressWarnings("unchecked")
        List<Long> res = redisTemplate.execute(
                SLIDING_WINDOW_SCRIPT,
                List.of(key),
                String.valueOf(nowMs),
                String.valueOf(windowMs),
                String.valueOf(limit),
                member
        );

        if (res == null || res.isEmpty()) {
            return;
        }
        long allowed = ((Number) res.get(0)).longValue();
        if (allowed == 0L) {
            long retryAfter = res.size() > 1 ? Math.max(1L, ((Number) res.get(1)).longValue()) : 60L;
            throw new ApiException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    baseMessage + "，请约 " + retryAfter + " 秒后重试。",
                    "RATE_LIMITED"
            );
        }
    }

    public void assertNotLocked(String scope, String subject, String baseMessage) {
        String lockKey = "rl:lock:" + scope + ":" + subject;
        Long ttlSec = redisTemplate.getExpire(lockKey);
        if (ttlSec != null && ttlSec > 0) {
            throw new ApiException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    baseMessage + "，请约 " + ttlSec + " 秒后重试。",
                    "ACCOUNT_LOCKED"
            );
        }
    }

    public void recordFailure(String scope, String subject, int maxFailures, long windowMs, long lockMs) {
        String failKey = "rl:fail:" + scope + ":" + subject;
        Long count = redisTemplate.opsForValue().increment(failKey);
        if (count != null && count == 1L) {
            redisTemplate.expire(failKey, Duration.ofMillis(windowMs));
        }
        if (count != null && count >= maxFailures) {
            String lockKey = "rl:lock:" + scope + ":" + subject;
            redisTemplate.opsForValue().set(lockKey, "1", Duration.ofMillis(lockMs));
            redisTemplate.delete(failKey);
        }
    }

    public void clearFailures(String scope, String subject) {
        redisTemplate.delete(List.of(
                "rl:fail:" + scope + ":" + subject,
                "rl:lock:" + scope + ":" + subject
        ));
    }
}
