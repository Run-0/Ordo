package com.ordo.modules.connection.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.CryptoService;
import com.ordo.common.OrdoProperties;
import com.ordo.modules.connection.model.PresetProviders;
import org.springframework.http.HttpStatus;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/**
 * Package-private state hydration, credential decryption, and public view projection
 * helper extracted from {@link ConnectionService}.
 */
final class ProviderStateStore {

    static final String META_ACTIVE_PROVIDER = "active_provider_id";
    static final String META_ACTIVE_MODEL = "active_model";
    static final String META_DELETED_PRESETS = "deleted_preset_providers";
    private static final TypeReference<List<String>> LIST_STRING_TYPE = new TypeReference<>() {};

    private final ConnectionRepository repository;
    private final CryptoService cryptoService;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    ProviderStateStore(
            ConnectionRepository repository,
            CryptoService cryptoService,
            OrdoProperties properties,
            ObjectMapper objectMapper
    ) {
        this.repository = repository;
        this.cryptoService = cryptoService;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    UserBundle loadUserBundle(long userId) {
        boolean allowLocal = properties.guard().allowLocalHttp();
        Map<String, String> meta = repository.getUserMeta(userId);
        Set<String> deletedPresets = parseDeletedPresets(meta.get(META_DELETED_PRESETS));

        Map<String, ProviderState> map = new LinkedHashMap<>();
        for (PresetProviders.Preset p : PresetProviders.ALL.values()) {
            if (p.hiddenInPresets()) continue;
            if (!allowLocal && p.noKeyNeeded()) continue;
            if (deletedPresets.contains(p.id())) continue;
            map.put(p.id(), new ProviderState(
                    p.id(), p.name(), false, p.noKeyNeeded(), p.baseUrl(), p.keyLink(),
                    new ArrayList<>(p.seedModels()), null, null, "", null,
                    PresetProviders.defaultThinkingModeForPreset(p.id()),
                    PresetProviders.defaultThinkingDialectForPreset(p.id()),
                    PresetProviders.defaultApiProtocolForPreset(p.id())
            ));
        }

        for (ConnectionRepository.ProviderRow row : repository.listUserProviders(userId)) {
            if (deletedPresets.contains(row.id())) continue;
            if (!allowLocal && row.noKeyNeeded()) continue;
            ProviderState existing = map.get(row.id());
            List<String> models = (row.models() != null && !row.models().isEmpty())
                    ? new ArrayList<>(row.models())
                    : (existing != null ? new ArrayList<>(existing.models) : new ArrayList<>());
            map.put(row.id(), new ProviderState(
                    row.id(),
                    (row.name() != null && !row.name().isBlank()) ? row.name() : (existing != null ? existing.name : row.id()),
                    row.custom(),
                    row.noKeyNeeded(),
                    (row.baseUrl() != null && !row.baseUrl().isBlank()) ? row.baseUrl() : (existing != null ? existing.baseUrl : ""),
                    (row.keyLink() != null && !row.keyLink().isBlank()) ? row.keyLink() : (existing != null ? existing.keyLink : ""),
                    models,
                    row.selectedModels() == null ? null : PresetProviders.normalizeModelsList(row.selectedModels()),
                    row.encryptedApiKey(),
                    row.keyHint() == null ? "" : row.keyHint(),
                    row.verifiedAt(),
                    PresetProviders.normalizeThinkingMode(
                            row.thinkingMode(),
                            existing != null ? existing.thinkingMode : PresetProviders.defaultThinkingModeForPreset(row.id())
                    ),
                    PresetProviders.normalizeThinkingDialect(
                            row.thinkingDialect(),
                            existing != null ? existing.thinkingDialect : PresetProviders.defaultThinkingDialectForPreset(row.id())
                    ),
                    PresetProviders.normalizeApiProtocol(
                            row.apiProtocol(),
                            existing != null ? existing.apiProtocol : PresetProviders.defaultApiProtocolForPreset(row.id())
                    )
            ));
        }

        String fallbackId = map.isEmpty() ? "DeepSeek" : map.keySet().iterator().next();
        String savedActiveProvider = meta.get(META_ACTIVE_PROVIDER);
        String activeProviderId = (savedActiveProvider != null && map.containsKey(savedActiveProvider))
                ? savedActiveProvider : fallbackId;
        String activeModel = meta.getOrDefault(META_ACTIVE_MODEL, PresetProviders.DEFAULT_MODEL);
        return new UserBundle(map, deletedPresets, activeProviderId, activeModel);
    }

    void persistProviderAndMeta(
            long userId,
            ProviderState entry,
            String activeProviderId,
            String activeModel,
            Set<String> deletedPresets
    ) {
        repository.upsertProvider(userId, entry.toRow());
        repository.upsertUserMeta(userId, META_ACTIVE_PROVIDER, activeProviderId);
        repository.upsertUserMeta(userId, META_ACTIVE_MODEL, activeModel);
        if (deletedPresets != null) {
            saveDeletedPresets(userId, deletedPresets);
        }
    }

    void saveDeletedPresets(long userId, Set<String> deletedPresets) {
        try {
            repository.upsertUserMeta(userId, META_DELETED_PRESETS, objectMapper.writeValueAsString(new ArrayList<>(deletedPresets)));
        } catch (Exception ex) {
            repository.upsertUserMeta(userId, META_DELETED_PRESETS, "[]");
        }
    }

    Set<String> parseDeletedPresets(String rawJson) {
        if (rawJson == null || rawJson.isBlank()) return new LinkedHashSet<>();
        try {
            return new LinkedHashSet<>(objectMapper.readValue(rawJson, LIST_STRING_TYPE));
        } catch (Exception ex) {
            return new LinkedHashSet<>();
        }
    }

    boolean isEntryReady(ProviderState entry) {
        if (entry == null) return false;
        if (entry.noKeyNeeded) {
            return entry.verifiedAt != null && !entry.verifiedAt.isBlank() && !entry.baseUrl.isBlank();
        }
        return entry.encryptedApiKey != null && !entry.encryptedApiKey.isBlank()
                && entry.verifiedAt != null && !entry.verifiedAt.isBlank();
    }

    String decryptKey(long userId, ProviderState entry) {
        if (entry.noKeyNeeded && (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank())) {
            return "";
        }
        if (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请先在设置页为当前渠道保存专用 API 密钥。");
        }
        return cryptoService.decryptSecret(entry.encryptedApiKey, userId, entry.id);
    }

    List<Map<String, Object>> toPublicProviders(Map<String, ProviderState> map) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (ProviderState p : map.values()) {
            boolean ready = isEntryReady(p);
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("id", p.id);
            item.put("name", p.name);
            item.put("custom", p.custom);
            item.put("noKeyNeeded", p.noKeyNeeded);
            item.put("hasKey", ready);
            item.put("keyHint", (ready && !p.noKeyNeeded) ? (!p.keyHint.isBlank() ? p.keyHint : "已加密托管") : "");
            item.put("baseUrl", p.baseUrl);
            item.put("keyLink", p.keyLink);
            item.put("models", new ArrayList<>(p.models));
            item.put("selectedModels", p.selectedModels == null ? null : new ArrayList<>(p.selectedModels));
            item.put("visibleModels", resolveVisibleModels(p));
            item.put("thinkingMode", PresetProviders.normalizeThinkingMode(p.thinkingMode, PresetProviders.THINKING_DEFAULT));
            item.put("thinkingDialect", PresetProviders.normalizeThinkingDialect(p.thinkingDialect, PresetProviders.DIALECT_NONE));
            item.put("apiProtocol", PresetProviders.normalizeApiProtocol(p.apiProtocol, PresetProviders.PROTOCOL_OPENAI_CHAT));
            out.add(item);
        }
        return out;
    }

    List<Map<String, Object>> toPublicDeletedPresets(Set<String> deleted) {
        boolean allowLocal = properties.guard().allowLocalHttp();
        List<Map<String, Object>> out = new ArrayList<>();
        for (String id : deleted) {
            PresetProviders.Preset conf = PresetProviders.ALL.get(id);
            if (conf == null || "Custom".equals(id) || (!allowLocal && conf.noKeyNeeded())) continue;
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("id", id);
            item.put("name", conf.name());
            item.put("baseUrl", conf.baseUrl());
            item.put("keyLink", conf.keyLink());
            out.add(item);
        }
        return out;
    }

    static List<String> resolveVisibleModels(ProviderState p) {
        if (p.selectedModels != null) {
            return new ArrayList<>(p.selectedModels);
        }
        return new ArrayList<>(p.models);
    }

    static String parseValidatedOption(Object raw, Set<String> allowed, boolean lowerCase, String errorMessage) {
        if (raw == null) return null;
        String val = String.valueOf(raw).trim();
        if (lowerCase) val = val.toLowerCase(Locale.ROOT);
        if (!allowed.contains(val)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, errorMessage);
        }
        return val;
    }

    static ProviderState resolveTargetProvider(
            UserBundle bundle,
            Map<String, Object> input,
            String rawId,
            boolean isNewCustom,
            boolean allowLocal,
            String explicitThinkingMode,
            String explicitThinkingDialect,
            String explicitApiProtocol
    ) {
        if (isNewCustom) {
            String name = input.get("name") instanceof String s ? s.trim() : "";
            if (name.isEmpty() || name.length() > 40 || name.indexOf('\0') >= 0) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "自定义渠道名称须为 1 到 40 个字。");
            }
            boolean noKeyNeeded = allowLocal && Boolean.TRUE.equals(input.get("noKeyNeeded"));
            return new ProviderState(
                    "custom-" + UUID.randomUUID().toString().substring(0, 8),
                    name, true, noKeyNeeded, "", "",
                    new ArrayList<>(), null, null, "", null,
                    explicitThinkingMode != null ? explicitThinkingMode : PresetProviders.THINKING_DEFAULT,
                    explicitThinkingDialect != null ? explicitThinkingDialect : PresetProviders.DIALECT_NONE,
                    explicitApiProtocol != null ? explicitApiProtocol : PresetProviders.PROTOCOL_OPENAI_CHAT
            );
        }
        ProviderState entry = bundle.providers().get(rawId);
        if (entry == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "所选供应商渠道不存在。");
        }
        if (entry.custom && input.get("name") instanceof String s && !s.trim().isEmpty()) {
            String nextName = s.trim();
            if (nextName.length() > 40 || nextName.indexOf('\0') >= 0) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "渠道名称长度无效。");
            }
            entry.name = nextName;
        }
        return entry;
    }

    static void mergeProviderModels(
            ProviderState entry,
            List<String> observed,
            List<String> explicitModels,
            boolean hasSelectedKey,
            List<String> explicitSelected
    ) {
        if (!observed.isEmpty()) {
            if (explicitModels != null && !explicitModels.isEmpty()) {
                List<String> combined = new ArrayList<>(observed);
                combined.addAll(explicitModels);
                entry.models = PresetProviders.normalizeModelsList(combined);
            } else {
                entry.models = new ArrayList<>(observed);
            }
        } else if (explicitModels != null) {
            entry.models = new ArrayList<>(explicitModels);
        } else if (entry.models.isEmpty() && PresetProviders.ALL.containsKey(entry.id)) {
            entry.models = new ArrayList<>(PresetProviders.ALL.get(entry.id).seedModels());
        }

        if (hasSelectedKey) {
            entry.selectedModels = explicitSelected;
            if (explicitSelected != null && !explicitSelected.isEmpty()) {
                List<String> combined = new ArrayList<>(entry.models);
                combined.addAll(explicitSelected);
                entry.models = PresetProviders.normalizeModelsList(combined);
            }
        } else if (!observed.isEmpty()) {
            if (entry.selectedModels != null) {
                Set<String> obsSet = new LinkedHashSet<>(entry.models);
                entry.selectedModels = entry.selectedModels.stream().filter(obsSet::contains).toList();
            } else {
                entry.selectedModels = PresetProviders.filterDefaultChatModels(entry.models);
            }
        } else if (explicitModels != null && entry.selectedModels != null) {
            Set<String> modelSet = new LinkedHashSet<>(entry.models);
            entry.selectedModels = entry.selectedModels.stream().filter(modelSet::contains).toList();
        }
    }

    static Map<String, Object> describeAvailability(boolean configured, Map<String, Object> usageSummary, Map<String, Object> lockInfo) {
        String code = "ready";
        String message = "本机安全护栏已就绪，可尝试 AI 请求。";
        if (usageSummary == null) {
            code = "usage_unreadable";
            message = "无法读取可靠的用量记录或防刷配置，已暂停 AI 调用；已有草稿仍可查看和编辑。";
        } else if (!configured) {
            code = "not_configured";
            message = "尚未配置可用的模型渠道。请在设置「AI 模型与连接」填写密钥；手动创作与已有草稿仍可使用。";
        } else if (lockInfo != null) {
            code = "request_locked";
            String kind = String.valueOf(lockInfo.get("kind"));
            if ("active".equals(kind)) {
                String taskName = String.valueOf(lockInfo.getOrDefault("taskLabel", "AI 任务"));
                message = "模型请求正在执行「" + taskName + "」，切换页面不会中断，完成后将自动刷新结果。";
            } else if ("stale".equals(kind)) {
                message = "检测到上次异常退出遗留的保护锁（当前无运行中任务），确认无其他任务后可点击「解除残留锁」恢复。";
            } else {
                message = "模型请求正在执行，或上次退出遗留了保护锁。请稍后刷新；若持续锁定，可在页面核对并解除残留锁。";
            }
        } else {
            boolean unlimited = Boolean.TRUE.equals(usageSummary.get("unlimited"));
            Double limit = usageSummary.get("dailyLimitCny") instanceof Number n ? n.doubleValue() : null;
            double spent = usageSummary.get("todaySpentCny") instanceof Number n ? n.doubleValue() : 0.0;
            if (!unlimited && limit != null && spent >= limit) {
                code = "daily_limit_reached";
                message = String.format("已达到每日防刷上限（¥%.2f），明日北京时间 00:00 自动重置，也可在设置中开启「不限制」。", limit);
            }
        }

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("code", code);
        out.put("canGenerateDraft", "ready".equals(code));
        out.put("message", message);
        out.put("checkedAt", Instant.now().toString());
        out.put("remoteChecked", false);
        if ("request_locked".equals(code) && lockInfo != null) {
            out.put("lockInfo", lockInfo);
        }
        return out;
    }

    record UserBundle(
            Map<String, ProviderState> providers,
            Set<String> deletedPresets,
            String activeProviderId,
            String activeModel
    ) {
    }

    static final class ProviderState {
        String id;
        String name;
        boolean custom;
        boolean noKeyNeeded;
        String baseUrl;
        String keyLink;
        List<String> models;
        List<String> selectedModels;
        String encryptedApiKey;
        String keyHint;
        String verifiedAt;
        String thinkingMode;
        String thinkingDialect;
        String apiProtocol;

        ProviderState(String id, String name, boolean custom, boolean noKeyNeeded, String baseUrl, String keyLink,
                      List<String> models, List<String> selectedModels, String encryptedApiKey, String keyHint,
                      String verifiedAt, String thinkingMode, String thinkingDialect, String apiProtocol) {
            this.id = id;
            this.name = name;
            this.custom = custom;
            this.noKeyNeeded = noKeyNeeded;
            this.baseUrl = baseUrl;
            this.keyLink = keyLink;
            this.models = models;
            this.selectedModels = selectedModels;
            this.encryptedApiKey = encryptedApiKey;
            this.keyHint = keyHint;
            this.verifiedAt = verifiedAt;
            this.thinkingMode = PresetProviders.normalizeThinkingMode(thinkingMode, PresetProviders.THINKING_DEFAULT);
            this.thinkingDialect = PresetProviders.normalizeThinkingDialect(thinkingDialect, PresetProviders.DIALECT_NONE);
            this.apiProtocol = PresetProviders.normalizeApiProtocol(apiProtocol, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        ConnectionRepository.ProviderRow toRow() {
            return new ConnectionRepository.ProviderRow(
                    id, name, custom, noKeyNeeded, baseUrl, keyLink,
                    models, selectedModels, encryptedApiKey, keyHint, verifiedAt, thinkingMode, thinkingDialect, apiProtocol
            );
        }
    }
}
