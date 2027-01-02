package com.ordo.modules.item.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.modules.item.entity.ItemEntity;
import com.ordo.modules.item.mapper.ItemMapper;
import com.ordo.modules.workspace.model.WorkspaceValidation;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Package-private shared persistence, optimistic locking, versioning, and JSON helpers for {@link ItemService}.
 */
final class ItemServiceSupport {

    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private static final TypeReference<List<Map<String, Object>>> LIST_MAP_TYPE = new TypeReference<>() {};

    record VersionHistoryUpdate(List<Map<String, Object>> versions, String latestVersionId) {}

    private final ItemMapper itemMapper;
    private final ObjectMapper objectMapper;

    ItemServiceSupport(ItemMapper itemMapper, ObjectMapper objectMapper) {
        this.itemMapper = itemMapper;
        this.objectMapper = objectMapper;
    }

    ItemEntity loadItemEntityOrThrow(long userId, String itemId) {
        ItemEntity item = itemMapper.selectOne(byUserAndId(userId, itemId));
        if (item == null) {
            throw ApiException.notFound("内容不存在。");
        }
        return item;
    }

    ItemEntity findItemEntity(long userId, String itemId) {
        return itemMapper.selectOne(byUserAndId(userId, itemId));
    }

    void updateWithOptimisticLockOrThrow(long userId, ItemEntity entity, String conflictMessage) {
        int updated = itemMapper.update(entity, byUserAndId(userId, entity.getId()));
        if (updated == 0) {
            throw ApiException.conflict(conflictMessage);
        }
    }

    void deleteItemEntity(long userId, String itemId) {
        itemMapper.delete(byUserAndId(userId, itemId));
    }

    static LambdaQueryWrapper<ItemEntity> byUserAndId(long userId, String itemId) {
        return new LambdaQueryWrapper<ItemEntity>()
                .eq(ItemEntity::getUserId, userId)
                .eq(ItemEntity::getId, itemId);
    }

    static ItemEntity newIdeaEntity(
            long userId,
            String title,
            String angle,
            String reason,
            int estimatedMinutes,
            OffsetDateTime ts
    ) {
        ItemEntity e = new ItemEntity();
        e.setUserId(userId);
        e.setId(UUID.randomUUID().toString());
        e.setTitle(title);
        e.setAngle(angle);
        e.setReason(reason);
        e.setEstimatedMinutes(estimatedMinutes);
        e.setStatus("idea");
        e.setBody("");
        e.setRevision(0);
        e.setExternalRecord(false);
        e.setArchived(false);
        e.setCreatedAt(ts);
        e.setUpdatedAt(ts);
        return e;
    }

    static void checkExpectedRevision(Map<String, Object> body, int currentRev, String conflictMessage) {
        if (!body.containsKey("expectedRevision")) {
            return;
        }
        Object raw = body.get("expectedRevision");
        if (!(raw instanceof Number num)) {
            throw ApiException.badRequest("版本号无效。");
        }
        double d = num.doubleValue();
        if (!Double.isFinite(d) || Math.floor(d) != d || d < 0 || d > Integer.MAX_VALUE) {
            throw ApiException.badRequest("版本号无效。");
        }
        int expected = (int) d;
        if (expected != currentRev) {
            throw ApiException.conflict(conflictMessage);
        }
    }

    static Map<String, Object> buildSnapshot(
            int revision,
            String title,
            String body,
            String source,
            String note
    ) {
        Map<String, Object> snap = new LinkedHashMap<>();
        snap.put("id", UUID.randomUUID().toString());
        snap.put("revision", revision);
        snap.put("title", title);
        snap.put("body", body);
        snap.put("source", source);
        snap.put("note", note == null ? "" : note);
        snap.put("savedAt", WorkspaceValidation.nowIso());
        return snap;
    }

    static VersionHistoryUpdate recordSnapshotIfChanged(
            List<Map<String, Object>> existingVersions,
            int currentRev,
            String oldTitle,
            String oldBody,
            String nextTitle,
            String nextBody,
            String source,
            String note
    ) {
        List<Map<String, Object>> versions = existingVersions;
        String latestVersionId = "";
        if (!oldBody.trim().isEmpty() && (!nextTitle.equals(oldTitle) || !nextBody.equals(oldBody))) {
            if (versions == null) {
                versions = new ArrayList<>();
            }
            Map<String, Object> newest = versions.isEmpty() ? null : versions.get(0);
            if (newest == null || !oldTitle.equals(newest.get("title")) || !oldBody.equals(newest.get("body"))) {
                Map<String, Object> snap = buildSnapshot(currentRev, oldTitle, oldBody, source, note);
                versions.add(0, snap);
                if (versions.size() > 10) {
                    versions = new ArrayList<>(versions.subList(0, 10));
                }
                latestVersionId = String.valueOf(snap.get("id"));
            } else {
                latestVersionId = String.valueOf(newest.getOrDefault("id", ""));
            }
        } else if (versions != null && !versions.isEmpty()) {
            latestVersionId = String.valueOf(versions.get(0).getOrDefault("id", ""));
        }
        return new VersionHistoryUpdate(versions, latestVersionId);
    }

    static Map<String, Object> toStringKeyMap(Map<?, ?> raw) {
        Map<String, Object> out = new LinkedHashMap<>();
        for (Map.Entry<?, ?> entry : raw.entrySet()) {
            if (entry.getKey() != null) {
                out.put(String.valueOf(entry.getKey()), entry.getValue());
            }
        }
        return out;
    }

    static String normalizeWhitespace(String s) {
        return s == null ? "" : s.replaceAll("\\s+", "");
    }

    static String sliceUtf16(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        return s.length() <= maxLen ? s : s.substring(0, maxLen);
    }

    static void requireObjectBody(Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求内容必须是一个对象。");
        }
    }

    Map<String, Object> readJsonMap(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON object", ex);
        }
    }

    List<Map<String, Object>> readJsonList(String json) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, LIST_MAP_TYPE);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to deserialize JSON list", ex);
        }
    }

    String writeJson(Object value) {
        if (value == null) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException ex) {
            throw ApiException.badRequest("数据序列化失败。");
        }
    }

    static String sourcesFingerprint(Object sourcesObj, ObjectMapper mapper) {
        if (!(sourcesObj instanceof List<?> list)) {
            return "[]";
        }
        List<Map<String, Object>> normalized = new ArrayList<>(list.size());
        for (Object entry : list) {
            if (entry instanceof Map<?, ?> m) {
                Map<String, Object> clean = new LinkedHashMap<>();
                clean.put("id", m.get("id"));
                clean.put("title", m.get("title"));
                clean.put("content", m.get("content"));
                clean.put("url", m.get("url"));
                clean.put("sourceType", m.get("sourceType"));
                clean.put("kind", m.get("kind"));
                normalized.add(clean);
            }
        }
        try {
            return mapper.writeValueAsString(normalized);
        } catch (JsonProcessingException ex) {
            return "";
        }
    }
}
