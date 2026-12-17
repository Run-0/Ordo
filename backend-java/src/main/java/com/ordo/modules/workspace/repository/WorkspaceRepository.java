package com.ordo.modules.workspace.repository;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

@Repository
public class WorkspaceRepository {

    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private static final TypeReference<List<Map<String, Object>>> LIST_MAP_TYPE = new TypeReference<>() {};

    private static final String DEFAULT_DEMO_SOURCE_TITLE = "内置演示：把一周待办整理成三类";
    private static final String DEFAULT_DEMO_SOURCE_CONTENT =
            "这是一份用于体验流程的自编演示资料，不是外部研究或产品测评。示例方法：把待办分成必须完成、可以推进、暂缓处理三类；为必须完成的事项补上下一步动作；周末记录哪些完成、哪些需要调整。没有真实试验结果，不可声称必然提高效率或节省了具体时长。正式发布前请替换为自己验证过的资料。";
    private static final String DEFAULT_SETUP_EVENT_MESSAGE =
            "本地工作台已准备好。当前尚未调用 AI 或连接平台账号，可先手动创作并管理知识库。";

    private final JdbcTemplate jdbcTemplate;
    private final ObjectMapper objectMapper;

    public WorkspaceRepository(JdbcTemplate jdbcTemplate, ObjectMapper objectMapper) {
        this.jdbcTemplate = jdbcTemplate;
        this.objectMapper = objectMapper;
    }

    /**
     * Atomically initializes a newly registered tenant's profile, demo source, and initial setup event.
     * Race-safe via ON CONFLICT DO NOTHING on profiles(user_id).
     */
    public void ensureUserWorkspaceInitialized(long userId) {
        Timestamp now = Timestamp.from(Instant.now());
        int inserted = jdbcTemplate.update(
                """
                INSERT INTO profiles (user_id, name, audience, positioning, platform, tone, writing_rules, weekly_hours, goal, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (user_id) DO NOTHING
                """,
                userId,
                "一人效率实验室",
                "希望把学习与工作安排得更清楚的大学生和职场新人",
                "分享亲自验证过的工具用法与小方法，一篇内容解决一个具体问题",
                "小红书图文",
                "清楚、具体、不夸大，不虚构使用体验",
                "",
                3,
                "每周完成 3 篇经过人工核实的图文，积累可复盘的内容记录",
                now
        );
        if (inserted > 0) {
            jdbcTemplate.update(
                    """
                    INSERT INTO sources (user_id, id, title, content, url, source_type, kind, index_status, created_at)
                    VALUES (?, ?, ?, ?, '', 'text', 'builtin', 'pending', ?)
                    ON CONFLICT (user_id, id) DO NOTHING
                    """,
                    userId,
                    UUID.randomUUID().toString(),
                    DEFAULT_DEMO_SOURCE_TITLE,
                    DEFAULT_DEMO_SOURCE_CONTENT,
                    now
            );
            appendEvent(userId, "setup", DEFAULT_SETUP_EVENT_MESSAGE);
        }
    }

    public Map<String, Object> loadState(long userId) {
        ensureUserWorkspaceInitialized(userId);

        Map<String, Object> profile = loadProfile(userId);
        List<Map<String, Object>> sources = listSources(userId);
        List<Map<String, Object>> items = listItems(userId);
        List<Map<String, Object>> playbook = listPlaybooks(userId);
        List<Map<String, Object>> diagnoses = listDiagnoses(userId);
        List<Map<String, Object>> events = listEvents(userId);

        Map<String, Object> state = new LinkedHashMap<>();
        state.put("schemaVersion", 1);
        state.put("mode", "template");
        state.put("profile", profile);
        state.put("sources", sources);
        state.put("items", items);
        state.put("playbook", playbook);
        state.put("diagnoses", diagnoses);
        state.put("events", events);
        return state;
    }

    public Map<String, Object> loadProfile(long userId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT name, audience, positioning, platform, tone, writing_rules, weekly_hours, goal
                FROM profiles
                WHERE user_id = ?
                """,
                (rs, rowNum) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("name", rs.getString("name"));
                    m.put("audience", rs.getString("audience"));
                    m.put("positioning", rs.getString("positioning"));
                    m.put("platform", rs.getString("platform"));
                    m.put("tone", rs.getString("tone"));
                    m.put("writingRules", rs.getString("writing_rules"));
                    m.put("weeklyHours", rs.getInt("weekly_hours"));
                    m.put("goal", rs.getString("goal"));
                    return m;
                },
                userId
        );
        if (rows.isEmpty()) {
            ensureUserWorkspaceInitialized(userId);
            return loadProfile(userId);
        }
        return rows.get(0);
    }

    public void updateProfile(long userId, Map<String, Object> profile) {
        jdbcTemplate.update(
                """
                UPDATE profiles
                SET name = ?, audience = ?, positioning = ?, platform = ?, tone = ?, writing_rules = ?, weekly_hours = ?, goal = ?, updated_at = NOW()
                WHERE user_id = ?
                """,
                profile.get("name"),
                profile.get("audience"),
                profile.get("positioning"),
                profile.get("platform"),
                profile.get("tone"),
                profile.get("writingRules"),
                profile.get("weeklyHours"),
                profile.get("goal"),
                userId
        );
    }

    public List<Map<String, Object>> listSources(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, title, content, url, source_type, kind, index_status, created_at
                FROM sources
                WHERE user_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (rs, rowNum) -> mapSourceRow(rs),
                userId
        );
    }

    public Optional<Map<String, Object>> findSource(long userId, String sourceId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, title, content, url, source_type, kind, index_status, created_at
                FROM sources
                WHERE user_id = ? AND id = ?
                """,
                (rs, rowNum) -> mapSourceRow(rs),
                userId,
                sourceId
        );
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public int countSources(long userId) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM sources WHERE user_id = ?",
                Integer.class,
                userId
        );
        return count == null ? 0 : count;
    }

    public void insertSource(long userId, String id, String title, String content, String url, String sourceType, String kind) {
        jdbcTemplate.update(
                """
                INSERT INTO sources (user_id, id, title, content, url, source_type, kind, index_status, indexed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, NOW())
                """,
                userId, id, title, content, url, sourceType, kind
        );
    }

    public void updateSource(long userId, String id, String title, String content) {
        jdbcTemplate.update(
                """
                UPDATE sources
                SET title = ?, content = ?, index_status = 'pending', indexed_at = NULL
                WHERE user_id = ? AND id = ?
                """,
                title, content, userId, id
        );
    }

    public boolean isSourceReferenced(long userId, String sourceId) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM item_sources WHERE user_id = ? AND source_id = ?",
                Integer.class,
                userId,
                sourceId
        );
        return count != null && count > 0;
    }

    public void deleteSource(long userId, String sourceId) {
        try {
            jdbcTemplate.update(
                    "DELETE FROM sources WHERE user_id = ? AND id = ?",
                    userId,
                    sourceId
            );
        } catch (DataIntegrityViolationException ex) {
            throw ApiException.badRequest("该资料已被内容引用，不能删除。");
        }
    }

    public List<Map<String, Object>> listPlaybooks(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, rule, scope, enabled, source_label, created_at, updated_at
                FROM playbooks
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (rs, rowNum) -> mapPlaybookRow(rs),
                userId
        );
    }

    public Optional<Map<String, Object>> findPlaybook(long userId, String id) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, rule, scope, enabled, source_label, created_at, updated_at
                FROM playbooks
                WHERE user_id = ? AND id = ?
                """,
                (rs, rowNum) -> mapPlaybookRow(rs),
                userId,
                id
        );
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public void insertPlaybook(long userId, String id, String rule, List<String> scope, boolean enabled, String evidence) {
        Timestamp now = Timestamp.from(Instant.now());
        jdbcTemplate.update(
                """
                INSERT INTO playbooks (user_id, id, rule, scope, enabled, source_label, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                userId,
                id,
                rule,
                WorkspaceValidation.serializePlaybookScope(scope),
                enabled,
                evidence == null ? "" : evidence,
                now,
                now
        );
    }

    public void updatePlaybook(long userId, String id, String rule, List<String> scope, boolean enabled, String evidence) {
        jdbcTemplate.update(
                """
                UPDATE playbooks
                SET rule = ?, scope = ?, enabled = ?, source_label = ?, updated_at = NOW()
                WHERE user_id = ? AND id = ?
                """,
                rule,
                WorkspaceValidation.serializePlaybookScope(scope),
                enabled,
                evidence == null ? "" : evidence,
                userId,
                id
        );
    }

    public void deletePlaybook(long userId, String id) {
        jdbcTemplate.update(
                "DELETE FROM playbooks WHERE user_id = ? AND id = ?",
                userId,
                id
        );
    }

    public List<Map<String, Object>> listDiagnoses(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, payload_json, created_at
                FROM diagnoses
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (rs, rowNum) -> {
                    Map<String, Object> parsed = readJsonMap(rs.getString("payload_json"));
                    if (parsed == null) {
                        parsed = new LinkedHashMap<>();
                    }
                    parsed.putIfAbsent("id", rs.getString("id"));
                    Timestamp ts = rs.getTimestamp("created_at");
                    if (ts != null) {
                        parsed.putIfAbsent("createdAt", WorkspaceValidation.formatIso(ts.toInstant()));
                    }
                    return parsed;
                },
                userId,
                WorkspaceValidation.MAX_DIAGNOSES
        );
    }

    public Optional<Map<String, Object>> findDiagnosis(long userId, String id) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                "SELECT id, payload_json, created_at FROM diagnoses WHERE user_id = ? AND id = ?",
                (rs, rowNum) -> {
                    Map<String, Object> parsed = readJsonMap(rs.getString("payload_json"));
                    if (parsed == null) {
                        parsed = new LinkedHashMap<>();
                    }
                    parsed.putIfAbsent("id", rs.getString("id"));
                    Timestamp ts = rs.getTimestamp("created_at");
                    if (ts != null) {
                        parsed.putIfAbsent("createdAt", WorkspaceValidation.formatIso(ts.toInstant()));
                    }
                    return parsed;
                },
                userId,
                id
        );
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public void insertDiagnosisAndPrune(long userId, Map<String, Object> record) {
        String id = String.valueOf(record.get("id"));
        String summary = String.valueOf(record.getOrDefault("coreConclusion", ""));
        Instant createdAt = WorkspaceValidation.parseInstantOrNull(record.get("createdAt"));
        Timestamp ts = Timestamp.from(createdAt != null ? createdAt : Instant.now());
        jdbcTemplate.update(
                """
                INSERT INTO diagnoses (user_id, id, summary, payload_json, created_at)
                VALUES (?, ?, ?, ?::jsonb, ?)
                """,
                userId,
                id,
                summary,
                writeJson(record),
                ts
        );
        jdbcTemplate.update(
                """
                DELETE FROM diagnoses
                WHERE user_id = ?
                  AND id NOT IN (
                      SELECT id FROM diagnoses WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ?
                  )
                """,
                userId,
                userId,
                WorkspaceValidation.MAX_DIAGNOSES
        );
    }

    public int deleteDiagnosis(long userId, String id) {
        return jdbcTemplate.update(
                "DELETE FROM diagnoses WHERE user_id = ? AND id = ?",
                userId,
                id
        );
    }

    public List<String> listItemSourceIds(long userId, String itemId) {
        return jdbcTemplate.query(
                "SELECT source_id FROM item_sources WHERE user_id = ? AND item_id = ? ORDER BY position ASC",
                (rs, rowNum) -> rs.getString("source_id"),
                userId,
                itemId
        );
    }

    public void replaceItemSources(long userId, String itemId, List<String> sourceIds) {
        jdbcTemplate.update(
                "DELETE FROM item_sources WHERE user_id = ? AND item_id = ?",
                userId,
                itemId
        );
        if (sourceIds == null || sourceIds.isEmpty()) {
            return;
        }
        for (int i = 0; i < sourceIds.size(); i++) {
            jdbcTemplate.update(
                    """
                    INSERT INTO item_sources (user_id, item_id, source_id, position)
                    VALUES (?, ?, ?, ?)
                    """,
                    userId,
                    itemId,
                    sourceIds.get(i),
                    i
            );
        }
    }

    public int updateItemReview(long userId, String itemId, int expectedRevision, Map<String, Object> review) {
        return jdbcTemplate.update(
                """
                UPDATE items
                SET review_json = ?::jsonb, status = 'reviewed', updated_at = NOW()
                WHERE user_id = ? AND id = ? AND revision = ? AND status <> 'published'
                """,
                writeJson(review),
                userId,
                itemId,
                expectedRevision
        );
    }

    public int updateItemStatusAtRevision(long userId, String itemId, int expectedRevision, String expectedStatus, String nextStatus) {
        return jdbcTemplate.update(
                """
                UPDATE items
                SET status = ?, updated_at = NOW()
                WHERE user_id = ? AND id = ? AND revision = ? AND status = ?
                """,
                nextStatus,
                userId,
                itemId,
                expectedRevision,
                expectedStatus
        );
    }

    public int markItemPublished(long userId, String itemId, int expectedRevision, String publishedTitle, Instant publishedAt) {
        return jdbcTemplate.update(
                """
                UPDATE items
                SET status = 'published', published_url = NULL, published_title = ?, published_at = ?, updated_at = NOW()
                WHERE user_id = ? AND id = ? AND revision = ? AND status = 'approved'
                """,
                publishedTitle,
                Timestamp.from(publishedAt),
                userId,
                itemId,
                expectedRevision
        );
    }

    public int updateItemPublishedTitle(long userId, String itemId, String publishedTitle) {
        return jdbcTemplate.update(
                """
                UPDATE items
                SET published_title = ?, updated_at = NOW()
                WHERE user_id = ? AND id = ? AND status = 'published'
                """,
                publishedTitle,
                userId,
                itemId
        );
    }

    public int updateItemMetrics(long userId, String itemId, Map<String, Object> metrics, String noteFormat) {
        return jdbcTemplate.update(
                """
                UPDATE items
                SET metrics_json = ?::jsonb, note_format = ?, updated_at = NOW()
                WHERE user_id = ? AND id = ? AND status = 'published'
                """,
                writeJson(metrics),
                noteFormat,
                userId,
                itemId
        );
    }

    public int updateItemArchived(long userId, String itemId, boolean archived) {
        if (archived) {
            return jdbcTemplate.update(
                    """
                    UPDATE items
                    SET archived = TRUE, updated_at = NOW()
                    WHERE user_id = ? AND id = ? AND status <> 'published'
                    """,
                    userId,
                    itemId
            );
        }
        return jdbcTemplate.update(
                """
                UPDATE items
                SET archived = FALSE, updated_at = NOW()
                WHERE user_id = ? AND id = ?
                """,
                userId,
                itemId
        );
    }

    @SuppressWarnings("unchecked")
    public List<String> replaceAllWorkspaceData(long userId, Map<String, Object> restoredState) {
        // Delete in FK-safe order (item_sources -> items -> sources [cascades source_chunks] -> playbooks -> diagnoses -> events)
        jdbcTemplate.update("DELETE FROM item_sources WHERE user_id = ?", userId);
        jdbcTemplate.update("DELETE FROM items WHERE user_id = ?", userId);
        jdbcTemplate.update("DELETE FROM sources WHERE user_id = ?", userId);
        jdbcTemplate.update("DELETE FROM playbooks WHERE user_id = ?", userId);
        jdbcTemplate.update("DELETE FROM diagnoses WHERE user_id = ?", userId);
        jdbcTemplate.update("DELETE FROM events WHERE user_id = ?", userId);

        Map<String, Object> profile = (Map<String, Object>) restoredState.get("profile");
        jdbcTemplate.update(
                """
                INSERT INTO profiles (user_id, name, audience, positioning, platform, tone, writing_rules, weekly_hours, goal, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    audience = EXCLUDED.audience,
                    positioning = EXCLUDED.positioning,
                    platform = EXCLUDED.platform,
                    tone = EXCLUDED.tone,
                    writing_rules = EXCLUDED.writing_rules,
                    weekly_hours = EXCLUDED.weekly_hours,
                    goal = EXCLUDED.goal,
                    updated_at = NOW()
                """,
                userId,
                profile.get("name"),
                profile.get("audience"),
                profile.get("positioning"),
                profile.get("platform"),
                profile.get("tone"),
                profile.get("writingRules") == null ? "" : profile.get("writingRules"),
                ((Number) profile.get("weeklyHours")).intValue(),
                profile.get("goal")
        );

        List<String> importedSourceIds = new ArrayList<>();
        List<Map<String, Object>> sources = (List<Map<String, Object>>) restoredState.get("sources");
        for (Map<String, Object> source : sources) {
            String sid = String.valueOf(source.get("id"));
            String sourceType = source.get("sourceType") instanceof String st ? st : "text";
            Instant createdAt = WorkspaceValidation.parseInstantOrNull(source.get("createdAt"));
            jdbcTemplate.update(
                    """
                    INSERT INTO sources (user_id, id, title, content, url, source_type, kind, index_status, indexed_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?)
                    """,
                    userId,
                    sid,
                    source.get("title"),
                    source.get("content"),
                    source.get("url") == null ? "" : source.get("url"),
                    sourceType,
                    source.get("kind"),
                    Timestamp.from(createdAt != null ? createdAt : Instant.now())
            );
            importedSourceIds.add(sid);
        }

        List<Map<String, Object>> items = (List<Map<String, Object>>) restoredState.get("items");
        for (Map<String, Object> item : items) {
            String itemId = String.valueOf(item.get("id"));
            Instant pubAt = WorkspaceValidation.parseInstantOrNull(item.get("publishedAt"));
            Instant createdAt = WorkspaceValidation.parseInstantOrNull(item.get("createdAt"));
            Instant updatedAt = WorkspaceValidation.parseInstantOrNull(item.get("updatedAt"));
            jdbcTemplate.update(
                    """
                    INSERT INTO items (
                        user_id, id, title, angle, reason, estimated_minutes, status, body, revision,
                        review_json, ai_json, versions_json, published_url, published_at, published_title,
                        metrics_json, external_record, note_format, archived, created_at, updated_at
                    )
                    VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?::jsonb, ?::jsonb, ?::jsonb, ?, ?, ?,
                        ?::jsonb, ?, ?, ?, ?, ?
                    )
                    """,
                    userId,
                    itemId,
                    item.get("title"),
                    item.get("angle"),
                    item.get("reason"),
                    ((Number) item.get("estimatedMinutes")).intValue(),
                    item.get("status"),
                    item.get("body"),
                    ((Number) item.get("revision")).intValue(),
                    writeJson(item.get("review")),
                    writeJson(item.get("ai")),
                    writeJson(item.get("versions")),
                    item.get("publishedUrl"),
                    pubAt == null ? null : Timestamp.from(pubAt),
                    item.get("publishedTitle"),
                    writeJson(item.get("metrics")),
                    Boolean.TRUE.equals(item.get("externalRecord")),
                    item.get("noteFormat"),
                    Boolean.TRUE.equals(item.get("archived")),
                    Timestamp.from(createdAt != null ? createdAt : Instant.now()),
                    Timestamp.from(updatedAt != null ? updatedAt : Instant.now())
            );
            if (item.get("sourceIds") instanceof List<?> rawSids) {
                int pos = 0;
                for (Object sidObj : rawSids) {
                    jdbcTemplate.update(
                            """
                            INSERT INTO item_sources (user_id, item_id, source_id, position)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT (user_id, item_id, source_id) DO NOTHING
                            """,
                            userId,
                            itemId,
                            String.valueOf(sidObj),
                            pos++
                    );
                }
            }
        }

        if (restoredState.get("playbook") instanceof List<?> rawPlaybook) {
            for (Object obj : rawPlaybook) {
                Map<String, Object> pb = (Map<String, Object>) obj;
                Instant createdAt = WorkspaceValidation.parseInstantOrNull(pb.get("createdAt"));
                Instant updatedAt = WorkspaceValidation.parseInstantOrNull(pb.get("updatedAt"));
                List<String> scope = (List<String>) pb.get("scope");
                jdbcTemplate.update(
                        """
                        INSERT INTO playbooks (user_id, id, rule, scope, enabled, source_label, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        userId,
                        pb.get("id"),
                        pb.get("rule"),
                        WorkspaceValidation.serializePlaybookScope(scope),
                        Boolean.TRUE.equals(pb.get("enabled")),
                        pb.get("evidence") == null ? "" : pb.get("evidence"),
                        Timestamp.from(createdAt != null ? createdAt : Instant.now()),
                        Timestamp.from(updatedAt != null ? updatedAt : Instant.now())
                );
            }
        }

        if (restoredState.get("diagnoses") instanceof List<?> rawDiagnoses) {
            for (Object obj : rawDiagnoses) {
                Map<String, Object> diag = (Map<String, Object>) obj;
                Instant createdAt = WorkspaceValidation.parseInstantOrNull(diag.get("createdAt"));
                jdbcTemplate.update(
                        """
                        INSERT INTO diagnoses (user_id, id, summary, payload_json, created_at)
                        VALUES (?, ?, ?, ?::jsonb, ?)
                        """,
                        userId,
                        diag.get("id"),
                        diag.get("coreConclusion") == null ? "" : String.valueOf(diag.get("coreConclusion")),
                        writeJson(diag),
                        Timestamp.from(createdAt != null ? createdAt : Instant.now())
                );
            }
        }

        // Insert events in reverse order (oldest first -> newest last) so ORDER BY seq DESC returns exact order
        if (restoredState.get("events") instanceof List<?> rawEvents) {
            for (int i = rawEvents.size() - 1; i >= 0; i--) {
                Map<String, Object> ev = (Map<String, Object>) rawEvents.get(i);
                Instant createdAt = WorkspaceValidation.parseInstantOrNull(ev.get("createdAt"));
                jdbcTemplate.update(
                        """
                        INSERT INTO events (user_id, id, type, message, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT (user_id, id) DO NOTHING
                        """,
                        userId,
                        ev.get("id"),
                        ev.get("type"),
                        ev.get("message"),
                        Timestamp.from(createdAt != null ? createdAt : Instant.now())
                );
            }
        }

        return importedSourceIds;
    }

    public List<Map<String, Object>> listItems(long userId) {
        Map<String, List<String>> itemSourcesMap = new LinkedHashMap<>();
        jdbcTemplate.query(
                """
                SELECT item_id, source_id
                FROM item_sources
                WHERE user_id = ?
                ORDER BY item_id ASC, position ASC
                """,
                rs -> {
                    String itemId = rs.getString("item_id");
                    String sourceId = rs.getString("source_id");
                    itemSourcesMap.computeIfAbsent(itemId, k -> new ArrayList<>()).add(sourceId);
                },
                userId
        );

        return jdbcTemplate.query(
                """
                SELECT id, title, angle, reason, estimated_minutes, status, body, revision,
                       review_json, ai_json, versions_json, published_url, published_at,
                       published_title, metrics_json, external_record, note_format, archived,
                       created_at, updated_at
                FROM items
                WHERE user_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (rs, rowNum) -> mapItemRow(rs, itemSourcesMap.getOrDefault(rs.getString("id"), Collections.emptyList())),
                userId
        );
    }

    public Optional<Map<String, Object>> findItem(long userId, String itemId) {
        List<String> sourceIds = jdbcTemplate.query(
                "SELECT source_id FROM item_sources WHERE user_id = ? AND item_id = ? ORDER BY position ASC",
                (rs, rowNum) -> rs.getString("source_id"),
                userId,
                itemId
        );
        List<Map<String, Object>> rows = jdbcTemplate.query(
                """
                SELECT id, title, angle, reason, estimated_minutes, status, body, revision,
                       review_json, ai_json, versions_json, published_url, published_at,
                       published_title, metrics_json, external_record, note_format, archived,
                       created_at, updated_at
                FROM items
                WHERE user_id = ? AND id = ?
                """,
                (rs, rowNum) -> mapItemRow(rs, sourceIds),
                userId,
                itemId
        );
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public int countItems(long userId) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM items WHERE user_id = ?",
                Integer.class,
                userId
        );
        return count == null ? 0 : count;
    }

    public void updateItemAfterMetricsImport(
            long userId,
            String itemId,
            String status,
            String publishedUrl,
            Instant publishedAt,
            String publishedTitle,
            String noteFormat,
            Map<String, Object> metrics
    ) {
        jdbcTemplate.update(
                """
                UPDATE items
                SET status = ?, published_url = ?, published_at = ?, published_title = ?,
                    note_format = ?, metrics_json = ?::jsonb, updated_at = NOW()
                WHERE user_id = ? AND id = ?
                """,
                status,
                publishedUrl,
                publishedAt == null ? null : Timestamp.from(publishedAt),
                publishedTitle,
                noteFormat,
                writeJson(metrics),
                userId,
                itemId
        );
    }

    public void insertExternalPublishedItem(
            long userId,
            String itemId,
            String title,
            String noteFormat,
            Instant publishedAt,
            Map<String, Object> metrics
    ) {
        Timestamp pubTs = Timestamp.from(publishedAt);
        Timestamp nowTs = Timestamp.from(Instant.now());
        jdbcTemplate.update(
                """
                INSERT INTO items (
                    user_id, id, title, angle, reason, estimated_minutes, status, body, revision,
                    review_json, ai_json, versions_json, published_url, published_at, published_title,
                    metrics_json, external_record, note_format, archived, created_at, updated_at
                )
                VALUES (
                    ?, ?, ?, ?, ?, 15, 'published', '', 1,
                    NULL, NULL, NULL, NULL, ?, NULL,
                    ?::jsonb, TRUE, ?, FALSE, ?, ?
                )
                """,
                userId,
                itemId,
                title,
                "外部平台发布记录（由小红书数据表导入）",
                "补充全量平台发布样本用于漏斗与复盘分析（非本工作台起草/审核稿件）",
                pubTs,
                writeJson(metrics),
                noteFormat,
                pubTs,
                nowTs
        );
    }

    public List<Map<String, Object>> listEvents(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, type, message, created_at
                FROM events
                WHERE user_id = ?
                ORDER BY seq DESC
                LIMIT ?
                """,
                (rs, rowNum) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getString("id"));
                    m.put("type", rs.getString("type"));
                    m.put("message", rs.getString("message"));
                    m.put("createdAt", WorkspaceValidation.formatIso(rs.getTimestamp("created_at").toInstant()));
                    return m;
                },
                userId,
                WorkspaceValidation.MAX_EVENTS
        );
    }

    public void appendEvent(long userId, String type, String message) {
        jdbcTemplate.update(
                """
                INSERT INTO events (user_id, id, type, message, created_at)
                VALUES (?, ?, ?, ?, NOW())
                """,
                userId,
                UUID.randomUUID().toString(),
                type,
                message
        );
        // Keep bounded event history per tenant
        jdbcTemplate.update(
                """
                DELETE FROM events
                WHERE user_id = ?
                  AND seq NOT IN (
                      SELECT seq FROM events WHERE user_id = ? ORDER BY seq DESC LIMIT ?
                  )
                """,
                userId,
                userId,
                WorkspaceValidation.MAX_EVENTS
        );
    }

    private Map<String, Object> mapSourceRow(ResultSet rs) throws SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        m.put("title", rs.getString("title"));
        m.put("content", rs.getString("content"));
        m.put("url", rs.getString("url"));
        String sourceType = rs.getString("source_type");
        if (sourceType != null && !sourceType.isBlank()) {
            m.put("sourceType", sourceType);
        }
        m.put("kind", rs.getString("kind"));
        m.put("indexStatus", rs.getString("index_status"));
        m.put("createdAt", WorkspaceValidation.formatIso(rs.getTimestamp("created_at").toInstant()));
        return m;
    }

    private Map<String, Object> mapPlaybookRow(ResultSet rs) throws SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        m.put("rule", rs.getString("rule"));
        m.put("scope", WorkspaceValidation.deserializePlaybookScope(rs.getString("scope")));
        m.put("evidence", rs.getString("source_label"));
        m.put("enabled", rs.getBoolean("enabled"));
        m.put("createdAt", WorkspaceValidation.formatIso(rs.getTimestamp("created_at").toInstant()));
        m.put("updatedAt", WorkspaceValidation.formatIso(rs.getTimestamp("updated_at").toInstant()));
        return m;
    }

    private Map<String, Object> mapItemRow(ResultSet rs, List<String> sourceIds) throws SQLException {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", rs.getString("id"));
        m.put("title", rs.getString("title"));
        m.put("angle", rs.getString("angle"));
        m.put("reason", rs.getString("reason"));
        m.put("estimatedMinutes", rs.getInt("estimated_minutes"));
        m.put("status", rs.getString("status"));
        m.put("body", rs.getString("body"));
        m.put("sourceIds", new ArrayList<>(sourceIds));
        m.put("revision", rs.getInt("revision"));
        m.put("review", readJsonMap(rs.getString("review_json")));
        Map<String, Object> ai = readJsonMap(rs.getString("ai_json"));
        if (ai != null) {
            m.put("ai", ai);
        }
        List<Map<String, Object>> versions = readJsonList(rs.getString("versions_json"));
        if (versions != null) {
            m.put("versions", versions);
        }
        m.put("publishedUrl", rs.getString("published_url"));
        Timestamp pubAt = rs.getTimestamp("published_at");
        m.put("publishedAt", pubAt == null ? null : WorkspaceValidation.formatIso(pubAt.toInstant()));
        m.put("publishedTitle", rs.getString("published_title"));
        m.put("metrics", readJsonMap(rs.getString("metrics_json")));
        m.put("externalRecord", rs.getBoolean("external_record"));
        m.put("noteFormat", rs.getString("note_format"));
        m.put("archived", rs.getBoolean("archived"));
        m.put("createdAt", WorkspaceValidation.formatIso(rs.getTimestamp("created_at").toInstant()));
        m.put("updatedAt", WorkspaceValidation.formatIso(rs.getTimestamp("updated_at").toInstant()));
        return m;
    }

    private Map<String, Object> readJsonMap(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON object from database", ex);
        }
    }

    private List<Map<String, Object>> readJsonList(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, LIST_MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON array from database", ex);
        }
    }

    private String writeJson(Object value) {
        if (value == null) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException ex) {
            throw ApiException.badRequest("数据序列化失败。");
        }
    }
}
