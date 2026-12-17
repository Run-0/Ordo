package com.ordo.modules.workspace.service;

import com.ordo.common.ApiException;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import com.ordo.modules.workspace.model.WorkspaceValidation;
import com.ordo.modules.workspace.repository.WorkspaceRepository;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
public class WorkspaceService {

    private static final Map<String, Integer> PROFILE_TEXT_LIMITS = Map.of(
            "name", 80,
            "audience", 300,
            "positioning", 600,
            "tone", 300,
            "goal", 600
    );

    private final WorkspaceRepository repository;
    private final ApplicationEventPublisher eventPublisher;

    public WorkspaceService(WorkspaceRepository repository, ApplicationEventPublisher eventPublisher) {
        this.repository = repository;
        this.eventPublisher = eventPublisher;
    }

    @Transactional
    public Map<String, Object> getState(long userId) {
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> updateProfile(long userId, Map<String, Object> body) {
        requireObjectBody(body);
        repository.ensureUserWorkspaceInitialized(userId);
        Map<String, Object> current = new LinkedHashMap<>(repository.loadProfile(userId));

        for (Map.Entry<String, Integer> entry : PROFILE_TEXT_LIMITS.entrySet()) {
            String key = entry.getKey();
            if (body.containsKey(key)) {
                current.put(key, WorkspaceValidation.requireText(body.get(key), "账号资料", entry.getValue()));
            }
        }
        if (body.containsKey("platform")) {
            current.put("platform", WorkspaceValidation.validatePlatformList(body.get("platform")));
        }
        if (body.containsKey("writingRules")) {
            current.put("writingRules", WorkspaceValidation.text(body.get("writingRules"), "写作要求与禁忌", 600, false));
        }
        if (body.containsKey("weeklyHours")) {
            current.put("weeklyHours", WorkspaceValidation.requireInt(body.get("weeklyHours"), "每周投入小时数", 1, 40));
        }

        repository.updateProfile(userId, current);
        repository.appendEvent(userId, "profile", "账号人设底稿已更新。已有草稿不会被覆盖。");
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> createSource(long userId, Map<String, Object> body) {
        requireObjectBody(body);
        repository.ensureUserWorkspaceInitialized(userId);

        if (repository.countSources(userId) >= WorkspaceValidation.MAX_SOURCES) {
            throw ApiException.badRequest("最多保留 " + WorkspaceValidation.MAX_SOURCES + " 份参考资料。");
        }

        String sourceType = "text";
        if (body.containsKey("sourceType") && body.get("sourceType") instanceof String st
                && WorkspaceValidation.ALLOWED_SOURCE_TYPES.contains(st)) {
            sourceType = st;
        }
        String title = WorkspaceValidation.requireText(body.get("title"), "资料标题", 200);
        String content = WorkspaceValidation.requireText(body.get("content"), "资料正文", WorkspaceValidation.MAX_SOURCE_CHARS);
        String url = WorkspaceValidation.validateHttpsUrl(body.getOrDefault("url", ""), false);

        String sourceId = UUID.randomUUID().toString();
        repository.insertSource(userId, sourceId, title, content, url, sourceType, "user");

        String label = switch (sourceType) {
            case "video_transcript" -> "短视频台词";
            case "manual_post" -> "历史笔记";
            default -> "资料";
        };
        repository.appendEvent(userId, "source", "已保存" + label + "「" + title + "」。链接仅作来源记录，不会自动抓取。");
        eventPublisher.publishEvent(new SourceIndexRequestedEvent(userId, sourceId, "create"));
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> updateSource(long userId, String sourceId, Map<String, Object> body) {
        requireObjectBody(body);
        repository.ensureUserWorkspaceInitialized(userId);

        Map<String, Object> existing = repository.findSource(userId, sourceId)
                .orElseThrow(() -> ApiException.notFound("资料不存在。"));
        if ("builtin".equals(existing.get("kind"))) {
            throw ApiException.badRequest("内置示例资料不能直接修改，你可以新建一份自己的资料。");
        }
        if (!body.containsKey("title") && !body.containsKey("content")) {
            throw ApiException.badRequest("没有提交需要修改的资料标题或正文。");
        }

        String nextTitle = body.containsKey("title")
                ? WorkspaceValidation.requireText(body.get("title"), "资料标题", 200)
                : String.valueOf(existing.get("title"));
        String nextContent = body.containsKey("content")
                ? WorkspaceValidation.requireText(body.get("content"), "资料正文", WorkspaceValidation.MAX_SOURCE_CHARS)
                : String.valueOf(existing.get("content"));

        repository.updateSource(userId, sourceId, nextTitle, nextContent);
        repository.appendEvent(userId, "source", "已修改资料「" + nextTitle + "」。");
        eventPublisher.publishEvent(new SourceIndexRequestedEvent(userId, sourceId, "update"));
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> deleteSource(long userId, String sourceId) {
        repository.ensureUserWorkspaceInitialized(userId);

        Map<String, Object> existing = repository.findSource(userId, sourceId)
                .orElseThrow(() -> ApiException.notFound("资料不存在。"));
        if (repository.isSourceReferenced(userId, sourceId)) {
            throw ApiException.badRequest("该资料已被内容引用，不能删除。");
        }

        repository.deleteSource(userId, sourceId);
        repository.appendEvent(userId, "source", "已删除资料「" + existing.get("title") + "」。");
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> createPlaybook(long userId, Map<String, Object> body) {
        requireObjectBody(body);
        repository.ensureUserWorkspaceInitialized(userId);

        List<Map<String, Object>> current = repository.listPlaybooks(userId);
        if (current.size() >= WorkspaceValidation.MAX_PLAYBOOK_TOTAL) {
            throw ApiException.badRequest("经验卡最多保存 " + WorkspaceValidation.MAX_PLAYBOOK_TOTAL + " 条，请先删除不需要的旧经验。");
        }

        String rule = WorkspaceValidation.requireText(body.get("rule"), "经验规则", 120);
        boolean duplicate = current.stream().anyMatch(entry -> rule.equals(entry.get("rule")));
        if (duplicate) {
            throw ApiException.badRequest("这条经验已经保存过了，无需重复添加。");
        }

        String evidence = body.containsKey("evidence") && body.get("evidence") != null
                ? WorkspaceValidation.text(body.get("evidence"), "依据说明", 160, false)
                : "";
        List<String> scope = WorkspaceValidation.normalizePlaybookScope(body.get("scope"));

        boolean enabled = true;
        if (body.containsKey("enabled")) {
            if (!(body.get("enabled") instanceof Boolean b)) {
                throw ApiException.badRequest("启用状态必须是布尔值。");
            }
            enabled = b;
        }
        long enabledCount = current.stream().filter(entry -> Boolean.TRUE.equals(entry.get("enabled"))).count();
        if (enabled && enabledCount >= WorkspaceValidation.MAX_PLAYBOOK_ENABLED) {
            throw ApiException.badRequest("当前最多同时启用 " + WorkspaceValidation.MAX_PLAYBOOK_ENABLED + " 条经验卡，以免挤占资料正文预算；请先停用一条旧经验。");
        }

        String id = UUID.randomUUID().toString();
        repository.insertPlaybook(userId, id, rule, scope, enabled, evidence);
        repository.appendEvent(userId, "playbook", "已采纳账号经验卡：「" + rule + "」。");
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> updatePlaybook(long userId, String playbookId, Map<String, Object> body) {
        requireObjectBody(body);
        repository.ensureUserWorkspaceInitialized(userId);

        List<Map<String, Object>> current = repository.listPlaybooks(userId);
        Map<String, Object> existing = current.stream()
                .filter(p -> playbookId.equals(p.get("id")))
                .findFirst()
                .orElseThrow(() -> ApiException.notFound("找不到这条经验卡。"));

        if (!body.containsKey("rule") && !body.containsKey("evidence") && !body.containsKey("scope") && !body.containsKey("enabled")) {
            throw ApiException.badRequest("没有提交需要修改的经验卡内容。");
        }

        String nextRule = String.valueOf(existing.get("rule"));
        if (body.containsKey("rule")) {
            String candidate = WorkspaceValidation.requireText(body.get("rule"), "经验规则", 120);
            boolean duplicate = current.stream()
                    .anyMatch(p -> !playbookId.equals(p.get("id")) && candidate.equals(p.get("rule")));
            if (duplicate) {
                throw ApiException.badRequest("已存在相同内容的操作经验卡。");
            }
            nextRule = candidate;
        }

        String nextEvidence = existing.get("evidence") == null ? "" : String.valueOf(existing.get("evidence"));
        if (body.containsKey("evidence")) {
            nextEvidence = body.get("evidence") == null
                    ? ""
                    : WorkspaceValidation.text(body.get("evidence"), "依据说明", 160, false);
        }

        @SuppressWarnings("unchecked")
        List<String> nextScope = (List<String>) existing.get("scope");
        if (body.containsKey("scope")) {
            nextScope = WorkspaceValidation.normalizePlaybookScope(body.get("scope"));
        }

        boolean prevEnabled = Boolean.TRUE.equals(existing.get("enabled"));
        boolean nextEnabled = prevEnabled;
        if (body.containsKey("enabled")) {
            if (!(body.get("enabled") instanceof Boolean b)) {
                throw ApiException.badRequest("启用状态必须是布尔值。");
            }
            if (b && !prevEnabled) {
                long enabledCount = current.stream().filter(p -> Boolean.TRUE.equals(p.get("enabled"))).count();
                if (enabledCount >= WorkspaceValidation.MAX_PLAYBOOK_ENABLED) {
                    throw ApiException.badRequest("当前最多同时启用 " + WorkspaceValidation.MAX_PLAYBOOK_ENABLED + " 条经验卡，请先停用一条旧经验。");
                }
            }
            nextEnabled = b;
        }

        repository.updatePlaybook(userId, playbookId, nextRule, nextScope, nextEnabled, nextEvidence);
        repository.appendEvent(userId, "playbook", "已更新经验卡「" + nextRule + "」" + (nextEnabled ? "" : "（已停用）") + "。");
        return repository.loadState(userId);
    }

    @Transactional
    public Map<String, Object> deletePlaybook(long userId, String playbookId) {
        repository.ensureUserWorkspaceInitialized(userId);

        Map<String, Object> existing = repository.findPlaybook(userId, playbookId)
                .orElseThrow(() -> ApiException.notFound("找不到这条经验卡。"));
        repository.deletePlaybook(userId, playbookId);
        repository.appendEvent(userId, "playbook", "已删除经验卡「" + existing.get("rule") + "」。");
        return repository.loadState(userId);
    }

    private static void requireObjectBody(Map<String, Object> body) {
        if (body == null) {
            throw ApiException.badRequest("请求内容必须是一个对象。");
        }
    }
}
