package com.ordo.modules.connection.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.OrdoProperties;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Repository
public class ConnectionRepository {

    private static final TypeReference<List<String>> LIST_STRING_TYPE = new TypeReference<>() {};
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};

    private final JdbcTemplate jdbcTemplate;
    private final ObjectMapper objectMapper;
    private final OrdoProperties properties;

    public ConnectionRepository(JdbcTemplate jdbcTemplate, ObjectMapper objectMapper, OrdoProperties properties) {
        this.jdbcTemplate = jdbcTemplate;
        this.objectMapper = objectMapper;
        this.properties = properties;
    }

    public Map<String, String> getUserMeta(long userId) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT key, value FROM user_meta WHERE user_id = ?",
                userId
        );
        Map<String, String> out = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            out.put(String.valueOf(r.get("key")), String.valueOf(r.get("value")));
        }
        return out;
    }

    public void upsertUserMeta(long userId, String key, String value) {
        jdbcTemplate.update(
                """
                INSERT INTO user_meta (user_id, key, value)
                VALUES (?, ?, ?)
                ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value
                """,
                userId, key, value
        );
    }

    public List<ProviderRow> listUserProviders(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, name, custom, no_key_needed, base_url, key_link,
                       models_json::text AS models_text,
                       selected_models_json::text AS selected_models_text,
                       encrypted_api_key, key_hint, verified_at, thinking_mode, thinking_dialect, api_protocol, updated_at
                FROM user_providers
                WHERE user_id = ?
                ORDER BY updated_at ASC
                """,
                (rs, rowNum) -> {
                    Timestamp verifiedTs = rs.getTimestamp("verified_at");
                    return new ProviderRow(
                            rs.getString("id"),
                            rs.getString("name"),
                            rs.getBoolean("custom"),
                            rs.getBoolean("no_key_needed"),
                            rs.getString("base_url"),
                            rs.getString("key_link"),
                            parseStringList(rs.getString("models_text"), List.of()),
                            rs.getString("selected_models_text") == null ? null : parseStringList(rs.getString("selected_models_text"), null),
                            rs.getString("encrypted_api_key"),
                            rs.getString("key_hint"),
                            verifiedTs == null ? null : verifiedTs.toInstant().toString(),
                            rs.getString("thinking_mode"),
                            rs.getString("thinking_dialect"),
                            rs.getString("api_protocol")
                    );
                },
                userId
        );
    }

    public void upsertProvider(long userId, ProviderRow row) {
        String modelsJson = toJson(row.models() == null ? List.of() : row.models());
        String selectedJson = row.selectedModels() == null ? null : toJson(row.selectedModels());
        OffsetDateTime verifiedAt = row.verifiedAt() == null ? null : OffsetDateTime.parse(row.verifiedAt());
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);

        jdbcTemplate.update(
                """
                INSERT INTO user_providers (
                    user_id, id, name, custom, no_key_needed, base_url, key_link,
                    models_json, selected_models_json, encrypted_api_key, key_hint, verified_at,
                    thinking_mode, thinking_dialect, api_protocol, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?::jsonb, ?::jsonb, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (user_id, id) DO UPDATE SET
                    name = EXCLUDED.name,
                    custom = EXCLUDED.custom,
                    no_key_needed = EXCLUDED.no_key_needed,
                    base_url = EXCLUDED.base_url,
                    key_link = EXCLUDED.key_link,
                    models_json = EXCLUDED.models_json,
                    selected_models_json = EXCLUDED.selected_models_json,
                    encrypted_api_key = EXCLUDED.encrypted_api_key,
                    key_hint = EXCLUDED.key_hint,
                    verified_at = EXCLUDED.verified_at,
                    thinking_mode = EXCLUDED.thinking_mode,
                    thinking_dialect = EXCLUDED.thinking_dialect,
                    api_protocol = EXCLUDED.api_protocol,
                    updated_at = EXCLUDED.updated_at
                """,
                userId, row.id(), row.name(), row.custom(), row.noKeyNeeded(), row.baseUrl(),
                row.keyLink() == null ? "" : row.keyLink(),
                modelsJson, selectedJson, row.encryptedApiKey(),
                row.keyHint() == null ? "" : row.keyHint(),
                verifiedAt,
                (row.thinkingMode() == null || row.thinkingMode().isBlank()) ? "default" : row.thinkingMode().trim(),
                (row.thinkingDialect() == null || row.thinkingDialect().isBlank()) ? "none" : row.thinkingDialect().trim(),
                (row.apiProtocol() == null || row.apiProtocol().isBlank()) ? "openai_chat" : row.apiProtocol().trim(),
                now
        );
    }

    public void deleteProvider(long userId, String providerId) {
        jdbcTemplate.update("DELETE FROM user_providers WHERE user_id = ? AND id = ?", userId, providerId);
    }

    public GuardSettingsRow getOrCreateGuardSettings(long userId) {
        List<GuardSettingsRow> rows = jdbcTemplate.query(
                "SELECT daily_limit_cny, last_daily_limit_cny, timezone FROM ai_guard_settings WHERE user_id = ?",
                (rs, i) -> new GuardSettingsRow(
                        rs.getBigDecimal("daily_limit_cny"),
                        rs.getBigDecimal("last_daily_limit_cny"),
                        rs.getString("timezone")
                ),
                userId
        );
        if (!rows.isEmpty()) {
            return rows.get(0);
        }
        BigDecimal defLimit = properties.guard().defaultDailyLimitCny();
        String tz = properties.guard().timezone();
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbcTemplate.update(
                """
                INSERT INTO ai_guard_settings (user_id, daily_limit_cny, last_daily_limit_cny, timezone, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id) DO NOTHING
                """,
                userId, defLimit, defLimit, tz, now
        );
        return new GuardSettingsRow(defLimit, defLimit, tz);
    }

    public void updateDailyLimit(long userId, BigDecimal dailyLimitCny) {
        getOrCreateGuardSettings(userId);
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        if (dailyLimitCny != null) {
            BigDecimal rounded = dailyLimitCny.setScale(4, RoundingMode.HALF_UP);
            jdbcTemplate.update(
                    "UPDATE ai_guard_settings SET daily_limit_cny = ?, last_daily_limit_cny = ?, updated_at = ? WHERE user_id = ?",
                    rounded, rounded, now, userId
            );
        } else {
            jdbcTemplate.update(
                    "UPDATE ai_guard_settings SET daily_limit_cny = NULL, updated_at = ? WHERE user_id = ?",
                    now, userId
            );
        }
    }

    public Map<String, Object> getUsageSummary(long userId, String dayKey) {
        GuardSettingsRow settings = getOrCreateGuardSettings(userId);

        Map<String, Object> todayRow = jdbcTemplate.queryForMap(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'success' AND COALESCE(task_label, '') NOT LIKE 'embedding_%' THEN estimated_cny ELSE 0 END), 0) AS spent,
                    COUNT(*) AS attempts,
                    COALESCE(SUM(total_tokens), 0) AS tokens
                FROM ai_usage_logs
                WHERE user_id = ? AND day_key = ?
                """,
                userId, dayKey
        );
        Map<String, Object> totalRow = jdbcTemplate.queryForMap(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'success' THEN estimated_cny ELSE 0 END), 0) AS spent,
                    COUNT(*) AS attempts,
                    COALESCE(SUM(total_tokens), 0) AS tokens
                FROM ai_usage_logs
                WHERE user_id = ?
                """,
                userId
        );

        double todaySpent = roundCost(toBigDecimal(todayRow.get("spent")));
        double totalSpent = roundCost(toBigDecimal(totalRow.get("spent")));
        Double dailyLimit = settings.dailyLimitCny() == null ? null : roundCost(settings.dailyLimitCny());
        Double lastLimit = settings.lastDailyLimitCny() == null ? dailyLimit : roundCost(settings.lastDailyLimitCny());
        Double remaining = dailyLimit == null ? null : Math.max(0.0, roundCost(BigDecimal.valueOf(dailyLimit - todaySpent)));

        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("mode", "daily_guard");
        summary.put("dayKey", dayKey);
        summary.put("dailyLimitCny", dailyLimit);
        summary.put("lastDailyLimitCny", lastLimit);
        summary.put("todaySpentCny", todaySpent);
        summary.put("todayRemainingCny", remaining);
        summary.put("todayAttempts", ((Number) todayRow.get("attempts")).intValue());
        summary.put("todayTokens", ((Number) todayRow.get("tokens")).longValue());
        summary.put("totalSpentCny", totalSpent);
        summary.put("totalAttempts", ((Number) totalRow.get("attempts")).intValue());
        summary.put("totalTokens", ((Number) totalRow.get("tokens")).longValue());
        summary.put("unlimited", dailyLimit == null);
        return summary;
    }

    public BigDecimal getTodaySpentCny(long userId, String dayKey) {
        BigDecimal val = jdbcTemplate.queryForObject(
                "SELECT COALESCE(SUM(CASE WHEN status = 'success' AND COALESCE(task_label, '') NOT LIKE 'embedding_%' THEN estimated_cny ELSE 0 END), 0) FROM ai_usage_logs WHERE user_id = ? AND day_key = ?",
                BigDecimal.class,
                userId, dayKey
        );
        return val == null ? BigDecimal.ZERO : val;
    }

    public Map<String, Object> getSourceIndexStats(long userId, String expectedModel) {
        return getSourceIndexStats(userId, expectedModel, 0);
    }

    public Map<String, Object> getSourceIndexStats(long userId, String expectedModel, int expectedDim) {
        String cleanExpected = expectedModel == null ? "" : expectedModel.trim();
        Map<String, Object> counts = jdbcTemplate.queryForMap(
                """
                SELECT
                    COUNT(*) AS total_sources,
                    COALESCE(SUM(CASE WHEN index_status = 'indexed' AND COALESCE(embedding_model, '') = ? AND (? <= 0 OR COALESCE(embedding_dim, 0) = ?) THEN 1 ELSE 0 END), 0) AS synced_sources,
                    COALESCE(SUM(CASE WHEN index_status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_sources,
                    COALESCE(SUM(CASE WHEN index_status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_sources,
                    COALESCE(SUM(CASE WHEN index_status = 'indexed' AND (COALESCE(embedding_model, '') <> ? OR (? > 0 AND COALESCE(embedding_dim, 0) <> ?)) THEN 1 ELSE 0 END), 0) AS stale_sources
                FROM sources
                WHERE user_id = ?
                """,
                cleanExpected, expectedDim, expectedDim, cleanExpected, expectedDim, expectedDim, userId
        );
        List<Map<String, Object>> failedItems = jdbcTemplate.query(
                """
                SELECT id, title, index_error
                FROM sources
                WHERE user_id = ? AND index_status = 'failed'
                ORDER BY created_at DESC
                LIMIT 5
                """,
                (rs, i) -> {
                    Map<String, Object> item = new LinkedHashMap<>();
                    item.put("id", rs.getString("id"));
                    item.put("title", rs.getString("title"));
                    String err = rs.getString("index_error");
                    item.put("error", err == null ? "" : err);
                    return item;
                },
                userId
        );

        Map<String, Object> stats = new LinkedHashMap<>();
        stats.put("totalSources", ((Number) counts.get("total_sources")).intValue());
        stats.put("syncedSources", ((Number) counts.get("synced_sources")).intValue());
        stats.put("pendingSources", ((Number) counts.get("pending_sources")).intValue());
        stats.put("failedSources", ((Number) counts.get("failed_sources")).intValue());
        stats.put("staleSources", ((Number) counts.get("stale_sources")).intValue());
        stats.put("failedItems", failedItems);
        return stats;
    }

    public int markAllSourcesPending(long userId) {
        return jdbcTemplate.update(
                "UPDATE sources SET index_status = 'pending', index_error = NULL WHERE user_id = ?",
                userId
        );
    }

    public int markStaleOrFailedSourcesPending(long userId, String expectedModel, boolean onlyFailed) {
        return markStaleOrFailedSourcesPending(userId, expectedModel, 0, onlyFailed);
    }

    public int markStaleOrFailedSourcesPending(long userId, String expectedModel, int expectedDim, boolean onlyFailed) {
        if (onlyFailed) {
            return jdbcTemplate.update(
                    "UPDATE sources SET index_status = 'pending', index_error = NULL WHERE user_id = ? AND index_status = 'failed'",
                    userId
            );
        }
        String cleanExpected = expectedModel == null ? "" : expectedModel.trim();
        return jdbcTemplate.update(
                "UPDATE sources SET index_status = 'pending', index_error = NULL WHERE user_id = ? AND (index_status <> 'indexed' OR COALESCE(embedding_model, '') <> ? OR (? > 0 AND COALESCE(embedding_dim, 0) <> ?))",
                userId, cleanExpected, expectedDim, expectedDim
        );
    }

    public List<String> listSourceIdsNeedingIndex(long userId, String expectedModel, boolean onlyFailed) {
        return listSourceIdsNeedingIndex(userId, expectedModel, 0, onlyFailed);
    }

    public List<String> listSourceIdsNeedingIndex(long userId, String expectedModel, int expectedDim, boolean onlyFailed) {
        if (onlyFailed) {
            return jdbcTemplate.queryForList(
                    "SELECT id FROM sources WHERE user_id = ? AND index_status = 'failed' ORDER BY created_at ASC",
                    String.class,
                    userId
            );
        }
        String cleanExpected = expectedModel == null ? "" : expectedModel.trim();
        return jdbcTemplate.queryForList(
                "SELECT id FROM sources WHERE user_id = ? AND (index_status <> 'indexed' OR COALESCE(embedding_model, '') <> ? OR (? > 0 AND COALESCE(embedding_dim, 0) <> ?)) ORDER BY created_at ASC",
                String.class,
                userId, cleanExpected, expectedDim, expectedDim
        );
    }

    public List<Map<String, Object>> listUsageLogs(long userId, int limit, String statusFilter) {
        int safeLimit = Math.min(100, Math.max(1, limit));
        boolean filterByStatus = statusFilter != null && List.of("success", "failed", "pending").contains(statusFilter);
        String sql = filterByStatus
                ? """
                  SELECT id, day_key, provider, model, status, prompt_tokens, completion_tokens, total_tokens,
                         estimated_cny, error_message, response_shape_json::text AS shape_text,
                         task_label, trace_id, ttft_ms, latency_ms, created_at, completed_at
                  FROM ai_usage_logs
                  WHERE user_id = ? AND status = ?
                  ORDER BY seq DESC LIMIT ?
                  """
                : """
                  SELECT id, day_key, provider, model, status, prompt_tokens, completion_tokens, total_tokens,
                         estimated_cny, error_message, response_shape_json::text AS shape_text,
                         task_label, trace_id, ttft_ms, latency_ms, created_at, completed_at
                  FROM ai_usage_logs
                  WHERE user_id = ?
                  ORDER BY seq DESC LIMIT ?
                  """;

        Object[] args = filterByStatus
                ? new Object[]{userId, statusFilter, safeLimit}
                : new Object[]{userId, safeLimit};

        return jdbcTemplate.query(sql, (rs, i) -> {
            Timestamp createdTs = rs.getTimestamp("created_at");
            Timestamp completedTs = rs.getTimestamp("completed_at");
            Instant created = createdTs == null ? null : createdTs.toInstant();
            Instant completed = completedTs == null ? null : completedTs.toInstant();
            Integer latencyMs = (Integer) rs.getObject("latency_ms");
            Long durationMs = latencyMs != null ? latencyMs.longValue()
                    : (created != null && completed != null && !completed.isBefore(created)
                    ? Duration.between(created, completed).toMillis() : null);

            String taskLabel = rs.getString("task_label");
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("id", rs.getString("id"));
            item.put("dayKey", rs.getString("day_key"));
            item.put("provider", rs.getString("provider"));
            item.put("model", rs.getString("model"));
            item.put("status", rs.getString("status"));
            item.put("taskLabel", (taskLabel == null || taskLabel.isBlank()) ? "AI 调用" : taskLabel.trim());
            item.put("promptTokens", rs.getInt("prompt_tokens"));
            item.put("completionTokens", rs.getInt("completion_tokens"));
            item.put("totalTokens", rs.getInt("total_tokens"));
            item.put("estimatedCny", roundCost(rs.getBigDecimal("estimated_cny")));
            item.put("errorMessage", rs.getString("error_message"));
            item.put("responseShape", parseMap(rs.getString("shape_text")));
            item.put("traceId", rs.getString("trace_id"));
            item.put("ttftMs", rs.getObject("ttft_ms"));
            item.put("createdAt", created == null ? null : created.toString());
            item.put("completedAt", completed == null ? null : completed.toString());
            item.put("durationMs", durationMs);
            return item;
        }, args);
    }

    public void insertUsageLog(
            long userId,
            String id,
            String dayKey,
            String provider,
            String model,
            String status,
            int promptTokens,
            int completionTokens,
            int totalTokens,
            BigDecimal estimatedCny,
            String errorMessage,
            String taskLabel,
            String traceId,
            Integer ttftMs,
            Integer latencyMs
    ) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        jdbcTemplate.update(
                """
                INSERT INTO ai_usage_logs (
                    user_id, id, day_key, provider, model, status,
                    prompt_tokens, completion_tokens, total_tokens, estimated_cny,
                    error_message, task_label, trace_id, ttft_ms, latency_ms, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                userId, id, dayKey, provider, model, status,
                promptTokens, completionTokens, totalTokens,
                estimatedCny == null ? BigDecimal.ZERO : estimatedCny.setScale(4, RoundingMode.HALF_UP),
                errorMessage, taskLabel, traceId, ttftMs, latencyMs, now, now
        );
    }

    private List<String> parseStringList(String json, List<String> fallback) {
        if (json == null || json.isBlank()) return fallback;
        try {
            return objectMapper.readValue(json, LIST_STRING_TYPE);
        } catch (Exception ex) {
            return fallback == null ? null : new ArrayList<>(fallback);
        }
    }

    private Map<String, Object> parseMap(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            return objectMapper.readValue(json, MAP_TYPE);
        } catch (Exception ex) {
            return null;
        }
    }

    private String toJson(Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (Exception ex) {
            return "[]";
        }
    }

    private static BigDecimal toBigDecimal(Object value) {
        if (value == null) return BigDecimal.ZERO;
        if (value instanceof BigDecimal bd) return bd;
        if (value instanceof Number n) return BigDecimal.valueOf(n.doubleValue());
        return new BigDecimal(value.toString());
    }

    private static double roundCost(BigDecimal bd) {
        if (bd == null) return 0.0;
        return bd.setScale(6, RoundingMode.HALF_UP).doubleValue();
    }

    public record ProviderRow(
            String id,
            String name,
            boolean custom,
            boolean noKeyNeeded,
            String baseUrl,
            String keyLink,
            List<String> models,
            List<String> selectedModels,
            String encryptedApiKey,
            String keyHint,
            String verifiedAt,
            String thinkingMode,
            String thinkingDialect,
            String apiProtocol
    ) {
        public ProviderRow(
                String id,
                String name,
                boolean custom,
                boolean noKeyNeeded,
                String baseUrl,
                String keyLink,
                List<String> models,
                List<String> selectedModels,
                String encryptedApiKey,
                String keyHint,
                String verifiedAt
        ) {
            this(id, name, custom, noKeyNeeded, baseUrl, keyLink, models, selectedModels, encryptedApiKey, keyHint, verifiedAt, "default", "none", "openai_chat");
        }

        public ProviderRow(
                String id,
                String name,
                boolean custom,
                boolean noKeyNeeded,
                String baseUrl,
                String keyLink,
                List<String> models,
                List<String> selectedModels,
                String encryptedApiKey,
                String keyHint,
                String verifiedAt,
                String thinkingMode
        ) {
            this(id, name, custom, noKeyNeeded, baseUrl, keyLink, models, selectedModels, encryptedApiKey, keyHint, verifiedAt, thinkingMode, "none", "openai_chat");
        }

        public ProviderRow(
                String id,
                String name,
                boolean custom,
                boolean noKeyNeeded,
                String baseUrl,
                String keyLink,
                List<String> models,
                List<String> selectedModels,
                String encryptedApiKey,
                String keyHint,
                String verifiedAt,
                String thinkingMode,
                String thinkingDialect
        ) {
            this(id, name, custom, noKeyNeeded, baseUrl, keyLink, models, selectedModels, encryptedApiKey, keyHint, verifiedAt, thinkingMode, thinkingDialect, "openai_chat");
        }
    }

    public record GuardSettingsRow(
            BigDecimal dailyLimitCny,
            BigDecimal lastDailyLimitCny,
            String timezone
    ) {
    }
}
