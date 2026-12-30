package com.ordo.guard;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;

@Service
public class AiDailyBudgetService {

    public static final long HAO_PER_CNY = 10_000L;
    private static final long LEDGER_TTL_SECONDS = 48L * 3600L;
    private static final String BUDGET_PREFIX = "budget:ai:";
    private static final DateTimeFormatter DB_DAY_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    private static final DateTimeFormatter REDIS_DAY_FMT = DateTimeFormatter.ofPattern("yyyyMMdd");

    private static final DefaultRedisScript<List> PRE_DEDUCT_SCRIPT = createPreDeductScript();
    private static final DefaultRedisScript<Long> SETTLE_SCRIPT = createSettleScript();

    private final StringRedisTemplate redisTemplate;
    private final ZoneId zoneId;
    private final long defaultReserveHao;

    public AiDailyBudgetService(StringRedisTemplate redisTemplate, OrdoProperties properties) {
        this.redisTemplate = redisTemplate;
        this.zoneId = ZoneId.of(properties.guard().timezone());
        this.defaultReserveHao = properties.guard().preDeductHao();
    }

    private static DefaultRedisScript<List> createPreDeductScript() {
        DefaultRedisScript<List> script = new DefaultRedisScript<>();
        script.setResultType(List.class);
        script.setScriptText("""
                local key = KEYS[1]
                local limitHao = tonumber(ARGV[1])
                local reserveHao = tonumber(ARGV[2])
                local dbBaselineHao = tonumber(ARGV[3])
                local ttlSec = tonumber(ARGV[4])

                local raw = redis.call('GET', key)
                local baseline = math.max(0, dbBaselineHao)
                local current = baseline
                if not raw then
                    redis.call('SET', key, tostring(current), 'EX', ttlSec)
                else
                    current = math.max(tonumber(raw) or 0, baseline)
                end

                if limitHao >= 0 and current >= limitHao then
                    return {0, current, 0}
                end

                local actualReserve = reserveHao
                if limitHao >= 0 then
                    local remaining = limitHao - current
                    if actualReserve > remaining then
                        actualReserve = remaining
                    end
                end
                if actualReserve < 0 then
                    actualReserve = 0
                end

                local nextVal = current + actualReserve
                redis.call('SET', key, tostring(nextVal), 'EX', ttlSec)
                return {1, nextVal, actualReserve}
                """);
        return script;
    }

    private static DefaultRedisScript<Long> createSettleScript() {
        DefaultRedisScript<Long> script = new DefaultRedisScript<>();
        script.setResultType(Long.class);
        script.setScriptText("""
                local key = KEYS[1]
                local reservedHao = tonumber(ARGV[1])
                local actualHao = tonumber(ARGV[2])
                local ttlSec = tonumber(ARGV[3])

                local raw = redis.call('GET', key)
                if not raw then
                    -- Key was evicted/lost (e.g. Redis restart); keep it absent so next preDeduct re-hydrates from PostgreSQL.
                    return 0
                end
                local current = tonumber(raw) or 0
                local nextVal = current - reservedHao + actualHao
                if nextVal < 0 then
                    nextVal = 0
                end
                redis.call('SET', key, tostring(nextVal), 'EX', ttlSec)
                return nextVal
                """);
        return script;
    }

    public String currentDbDayKey() {
        return ZonedDateTime.now(zoneId).format(DB_DAY_FMT);
    }

    public String currentRedisDayKey() {
        return ZonedDateTime.now(zoneId).format(REDIS_DAY_FMT);
    }

    public String dbDayKeyAt(Instant instant) {
        return ZonedDateTime.ofInstant(instant, zoneId).format(DB_DAY_FMT);
    }

    public BudgetReservation preDeduct(long userId, BigDecimal dailyLimitCny, BigDecimal dbTodaySpentCny) {
        return preDeduct(userId, dailyLimitCny, dbTodaySpentCny, defaultReserveHao);
    }

    public BudgetReservation preDeduct(long userId, BigDecimal dailyLimitCny, BigDecimal dbTodaySpentCny, long reserveHao) {
        String dbDay = currentDbDayKey();
        return preDeductForDay(userId, dailyLimitCny, dbDay, dbTodaySpentCny, reserveHao);
    }

    public BudgetReservation preDeductForDay(long userId, BigDecimal dailyLimitCny, String dbDayKey, BigDecimal dbTodaySpentCny) {
        return preDeductForDay(userId, dailyLimitCny, dbDayKey, dbTodaySpentCny, defaultReserveHao);
    }

    public BudgetReservation preDeductForDay(
            long userId,
            BigDecimal dailyLimitCny,
            String dbDayKey,
            BigDecimal dbTodaySpentCny,
            long reserveHao
    ) {
        String dbDay;
        String redisDay;
        if (dbDayKey != null && dbDayKey.matches("\\d{4}-\\d{2}-\\d{2}")) {
            dbDay = dbDayKey;
            redisDay = dbDayKey.replace("-", "");
        } else {
            ZonedDateTime now = ZonedDateTime.now(zoneId);
            dbDay = now.format(DB_DAY_FMT);
            redisDay = now.format(REDIS_DAY_FMT);
        }
        String key = BUDGET_PREFIX + userId + ":" + redisDay;

        long limitHao = dailyLimitCny == null ? -1L : cnyToHao(dailyLimitCny);
        long baselineHao = cnyToHao(dbTodaySpentCny == null ? BigDecimal.ZERO : dbTodaySpentCny);
        long safeReserve = Math.max(0L, reserveHao);

        @SuppressWarnings("unchecked")
        List<Long> res = redisTemplate.execute(
                PRE_DEDUCT_SCRIPT,
                List.of(key),
                String.valueOf(limitHao),
                String.valueOf(safeReserve),
                String.valueOf(baselineHao),
                String.valueOf(LEDGER_TTL_SECONDS)
        );

        if (res == null || res.isEmpty()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "预算账本服务暂不可用，已暂停 AI 调用。");
        }
        long allowed = ((Number) res.get(0)).longValue();
        if (allowed == 0L) {
            String limitStr = dailyLimitCny == null ? "0.00" : dailyLimitCny.setScale(2, RoundingMode.HALF_UP).toPlainString();
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    "已达到每日防刷上限（¥" + limitStr + "），明日北京时间 00:00 自动重置，也可在设置开启「不限制」。",
                    "DAILY_LIMIT_REACHED"
            );
        }
        long reserved = res.size() > 2 ? ((Number) res.get(2)).longValue() : safeReserve;
        return new BudgetReservation(userId, redisDay, dbDay, reserved);
    }

    public long settle(BudgetReservation reservation, BigDecimal actualCostCny) {
        if (reservation == null) {
            return 0L;
        }
        String key = BUDGET_PREFIX + reservation.userId() + ":" + reservation.redisDayKey();
        long actualHao = cnyToHao(actualCostCny == null ? BigDecimal.ZERO : actualCostCny);
        Long nextVal = redisTemplate.execute(
                SETTLE_SCRIPT,
                List.of(key),
                String.valueOf(reservation.reservedHao()),
                String.valueOf(actualHao),
                String.valueOf(LEDGER_TTL_SECONDS)
        );
        return nextVal == null ? 0L : nextVal;
    }

    public long getRedisSpentHao(long userId) {
        String key = BUDGET_PREFIX + userId + ":" + currentRedisDayKey();
        String raw = redisTemplate.opsForValue().get(key);
        if (raw == null || raw.isBlank()) {
            return 0L;
        }
        try {
            return Math.max(0L, Long.parseLong(raw));
        } catch (NumberFormatException ex) {
            return 0L;
        }
    }

    public static long cnyToHao(BigDecimal cny) {
        if (cny == null || cny.signum() <= 0) {
            return 0L;
        }
        return cny.multiply(BigDecimal.valueOf(HAO_PER_CNY))
                .setScale(0, RoundingMode.HALF_UP)
                .longValue();
    }

    public static BigDecimal haoToCny(long hao) {
        if (hao <= 0) {
            return BigDecimal.ZERO.setScale(4, RoundingMode.HALF_UP);
        }
        return BigDecimal.valueOf(hao)
                .divide(BigDecimal.valueOf(HAO_PER_CNY), 4, RoundingMode.HALF_UP);
    }

    public record BudgetReservation(
            long userId,
            String redisDayKey,
            String dbDayKey,
            long reservedHao
    ) {
    }
}
