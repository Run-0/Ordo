package com.ordo.modules.connection.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.CryptoService;
import com.ordo.common.OrdoProperties;
import com.ordo.common.SsrfGuard;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.model.PresetProviders;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class ConnectionService {

    private static final String META_ACTIVE_PROVIDER = "active_provider_id";
    private static final String META_ACTIVE_MODEL = "active_model";
    private static final String META_DELETED_PRESETS = "deleted_preset_providers";
    private static final TypeReference<List<String>> LIST_STRING_TYPE = new TypeReference<>() {};

    private final ConnectionRepository repository;
    private final CryptoService cryptoService;
    private final SsrfGuard ssrfGuard;
    private final ProviderHttpClient providerHttpClient;
    private final AiConcurrencyLockService lockService;
    private final AiDailyBudgetService budgetService;
    private final OrdoProperties properties;
    private final ObjectMapper objectMapper;

    public ConnectionService(
            ConnectionRepository repository,
            CryptoService cryptoService,
            SsrfGuard ssrfGuard,
            ProviderHttpClient providerHttpClient,
            AiConcurrencyLockService lockService,
            AiDailyBudgetService budgetService,
            OrdoProperties properties,
            ObjectMapper objectMapper
    ) {
        this.repository = repository;
        this.cryptoService = cryptoService;
        this.ssrfGuard = ssrfGuard;
        this.providerHttpClient = providerHttpClient;
        this.lockService = lockService;
        this.budgetService = budgetService;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> getStatus(long userId) {
        String dayKey = budgetService.currentDbDayKey();
        Map<String, Object> usageSummary = repository.getUsageSummary(userId, dayKey);
        UserBundle bundle = loadUserBundle(userId);

        ProviderState activeEntry = bundle.providers().get(bundle.activeProviderId());
        if (activeEntry == null && !bundle.providers().isEmpty()) {
            activeEntry = bundle.providers().values().iterator().next();
        }
        List<ProviderState> readyList = bundle.providers().values().stream().filter(this::isEntryReady).toList();
        boolean configured = isEntryReady(activeEntry) || !readyList.isEmpty();
        ProviderState displayEntry = isEntryReady(activeEntry)
                ? activeEntry
                : (!readyList.isEmpty() ? readyList.get(0) : activeEntry);

        String effectiveModel;
        if (displayEntry != null && activeEntry != null && displayEntry.id.equals(activeEntry.id)) {
            effectiveModel = (bundle.activeModel() != null && !bundle.activeModel().isBlank())
                    ? bundle.activeModel()
                    : (!displayEntry.models.isEmpty() ? displayEntry.models.get(0) : PresetProviders.DEFAULT_MODEL);
        } else {
            effectiveModel = (displayEntry != null && !displayEntry.models.isEmpty())
                    ? displayEntry.models.get(0)
                    : PresetProviders.DEFAULT_MODEL;
        }

        Map<String, Object> lockInfo = lockService.inspectLock(userId);
        Map<String, Object> availability = describeAvailability(configured, usageSummary, lockInfo);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("configured", configured);
        result.put("provider", displayEntry != null ? displayEntry.id : "DeepSeek");
        result.put("providerId", displayEntry != null ? displayEntry.id : "DeepSeek");
        result.put("providerName", displayEntry != null ? displayEntry.name : "DeepSeek");
        result.put("model", effectiveModel);
        result.put("baseUrl", displayEntry != null ? displayEntry.baseUrl : PresetProviders.DEFAULT_API);
        result.put("lastVerifiedAt", displayEntry != null ? displayEntry.verifiedAt : null);
        result.put("providers", toPublicProviders(bundle.providers()));
        result.put("deletedPresets", toPublicDeletedPresets(bundle.deletedPresets()));
        result.put("usageSummary", usageSummary);
        result.put("availability", availability);
        return result;
    }

    public Map<String, Object> probeBalance(long userId) {
        UserBundle bundle = loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(bundle.activeProviderId());
        if (entry == null) {
            entry = bundle.providers().get("DeepSeek");
        }
        if (!isEntryReady(entry)) {
            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", entry != null && "DeepSeek".equals(entry.id));
            res.put("checked", false);
            res.put("message", "尚未配置可用密钥。");
            return res;
        }
        if (!"DeepSeek".equals(entry.id)) {
            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", false);
            res.put("checked", false);
            res.put("message", entry.name + " 暂不支持自动查询账户余额。");
            return res;
        }
        try {
            String apiKey = decryptKey(userId, entry);
            JsonNode raw = providerHttpClient.getJson(entry.baseUrl, "/user/balance", apiKey);
            JsonNode infos = raw.path("balance_infos");
            JsonNode info = null;
            if (infos.isArray()) {
                for (JsonNode item : infos) {
                    if ("CNY".equals(item.path("currency").asText())) {
                        info = item;
                        break;
                    }
                }
                if (info == null && !infos.isEmpty()) {
                    info = infos.get(0);
                }
            }
            Double granted = parseDecimalField(info == null ? null : info.path("granted_balance"));
            Double topped = parseDecimalField(info == null ? null : info.path("topped_up_balance"));
            Double parsedTotal = parseDecimalField(info == null ? null : info.path("total_balance"));
            double totalCny = parsedTotal != null ? parsedTotal : ((granted != null ? granted : 0.0) + (topped != null ? topped : 0.0));

            Map<String, Object> res = new LinkedHashMap<>();
            res.put("supported", true);
            res.put("checked", true);
            res.put("available", raw.path("is_available").asBoolean(false));
            res.put("currency", info != null && info.has("currency") ? info.path("currency").asText("CNY") : "CNY");
            res.put("totalCny", totalCny);
            res.put("grantedCny", granted);
            res.put("toppedUpCny", topped);
            res.put("checkedAt", Instant.now().toString());
            return res;
        } catch (ApiException ex) {
            return Map.of("supported", true, "checked", false, "message", ex.getMessage());
        } catch (Exception ex) {
            return Map.of("supported", true, "checked", false, "message", "远端账户余额查询失败，请检查网络连接。");
        }
    }

    public Map<String, Object> listUsageLogs(long userId, int limit, String statusFilter) {
        String dayKey = budgetService.currentDbDayKey();
        Map<String, Object> summary = repository.getUsageSummary(userId, dayKey);
        List<Map<String, Object>> logs = repository.listUsageLogs(userId, limit, statusFilter);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("summary", summary);
        out.put("logs", logs);
        return out;
    }

    @Transactional
    public Map<String, Object> installKey(long userId, Map<String, Object> input) {
        String provider = input.get("provider") instanceof String s && PresetProviders.ALL.containsKey(s)
                ? s : "DeepSeek";
        String apiKey = input.get("apiKey") instanceof String s ? s.trim() : "";
        String model = input.get("model") instanceof String s ? s.trim() : "";
        String rawBaseUrl = input.get("baseUrl") instanceof String s ? s.trim() : "";

        PresetProviders.validateKeyFormat(provider, apiKey);
        PresetProviders.Preset preset = PresetProviders.ALL.getOrDefault(provider, PresetProviders.ALL.get("DeepSeek"));
        if (model.isEmpty()) {
            model = preset.defaultModel();
        }
        boolean allowLocal = properties.guard().allowLocalHttp();
        String baseUrl = ssrfGuard.normalizeAndValidateBaseUrl(rawBaseUrl.isEmpty() ? preset.baseUrl() : rawBaseUrl, allowLocal);

        Map<String, Object> verifiedBalance = null;
        List<String> observedModels;
        if ("DeepSeek".equals(provider)) {
            JsonNode bal = providerHttpClient.getJson(baseUrl, "/user/balance", apiKey);
            verifiedBalance = verifyDeepSeekBalance(bal);
            JsonNode modelsNode = providerHttpClient.getJson(baseUrl, "/models", apiKey);
            observedModels = extractModelIds(modelsNode);
            if (!observedModels.contains(model)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "当前账号可用模型列表中没有已配置型号（" + model + "），未保存密钥。");
            }
        } else {
            JsonNode probeNode = providerHttpClient.getJson(baseUrl, preset.probePath(), apiKey);
            observedModels = extractModelIds(probeNode);
        }

        String encrypted = cryptoService.encryptSecret(apiKey, userId, provider);
        String keyHint = cryptoService.maskKeyHint(apiKey);
        String verifiedAt = Instant.now().toString();

        List<String> mergedModels = new ArrayList<>();
        mergedModels.add(model);
        for (String m : observedModels) {
            if (!mergedModels.contains(m)) mergedModels.add(m);
        }

        ConnectionRepository.ProviderRow row = new ConnectionRepository.ProviderRow(
                provider, preset.name(), "Custom".equals(provider), preset.noKeyNeeded(),
                baseUrl, preset.keyLink(), mergedModels, null, encrypted, keyHint, verifiedAt,
                PresetProviders.defaultThinkingModeForPreset(provider),
                PresetProviders.inferThinkingDialect(provider, baseUrl)
        );
        repository.upsertProvider(userId, row);
        repository.upsertUserMeta(userId, META_ACTIVE_PROVIDER, provider);
        repository.upsertUserMeta(userId, META_ACTIVE_MODEL, model);

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("verifiedBalance", verifiedBalance);
        res.put("observedModelIds", observedModels);
        return res;
    }

    @Transactional
    public Map<String, Object> saveProvider(long userId, Map<String, Object> input) {
        List<String> explicitModels = input.containsKey("models") && input.get("models") != null
                ? PresetProviders.validateModelArrayInput(input.get("models"), "模型列表")
                : null;
        boolean hasSelectedKey = input.containsKey("selectedModels");
        List<String> explicitSelected = !hasSelectedKey ? null
                : (input.get("selectedModels") == null ? null : PresetProviders.validateModelArrayInput(input.get("selectedModels"), "可见模型列表"));

        boolean hasThinkingMode = input.containsKey("thinkingMode");
        String explicitThinkingMode = null;
        if (hasThinkingMode && input.get("thinkingMode") != null) {
            String rawThinking = String.valueOf(input.get("thinkingMode")).trim();
            if (!PresetProviders.VALID_THINKING_MODES.contains(rawThinking)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "深度思考控制参数无效。");
            }
            explicitThinkingMode = rawThinking;
        }
        boolean hasThinkingDialect = input.containsKey("thinkingDialect");
        String explicitThinkingDialect = null;
        if (hasThinkingDialect && input.get("thinkingDialect") != null) {
            String rawDialect = String.valueOf(input.get("thinkingDialect")).trim();
            if (!PresetProviders.VALID_THINKING_DIALECTS.contains(rawDialect)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "深度思考协议方言参数无效。");
            }
            explicitThinkingDialect = rawDialect;
        }
        boolean hasApiProtocol = input.containsKey("apiProtocol");
        String explicitApiProtocol = null;
        if (hasApiProtocol && input.get("apiProtocol") != null) {
            String rawProtocol = String.valueOf(input.get("apiProtocol")).trim().toLowerCase(java.util.Locale.ROOT);
            if (!PresetProviders.VALID_API_PROTOCOLS.contains(rawProtocol)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "接口协议参数无效。");
            }
            explicitApiProtocol = rawProtocol;
        }

        UserBundle bundle = loadUserBundle(userId);
        String rawId = input.get("id") instanceof String s ? s.trim() : "";
        boolean isNewCustom = Boolean.TRUE.equals(input.get("custom"))
                && (rawId.isEmpty() || !bundle.providers().containsKey(rawId));
        boolean allowLocal = properties.guard().allowLocalHttp();

        ProviderState entry;
        if (isNewCustom) {
            String name = input.get("name") instanceof String s ? s.trim() : "";
            if (name.isEmpty() || name.length() > 40 || name.indexOf('\0') >= 0) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "自定义渠道名称须为 1 到 40 个字。");
            }
            boolean noKeyNeeded = allowLocal && Boolean.TRUE.equals(input.get("noKeyNeeded"));
            entry = new ProviderState(
                    "custom-" + UUID.randomUUID().toString().substring(0, 8),
                    name, true, noKeyNeeded, "", "",
                    new ArrayList<>(), null, null, "", null,
                    explicitThinkingMode != null ? explicitThinkingMode : PresetProviders.THINKING_DEFAULT,
                    explicitThinkingDialect != null ? explicitThinkingDialect : PresetProviders.DIALECT_NONE,
                    explicitApiProtocol != null ? explicitApiProtocol : PresetProviders.PROTOCOL_OPENAI_CHAT
            );
        } else {
            entry = bundle.providers().get(rawId);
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
        }

        String rawUrl = input.get("baseUrl") instanceof String s ? s : entry.baseUrl;
        boolean pastedResponsesEndpoint = rawUrl != null
                && rawUrl.trim().replaceAll("/+$", "").toLowerCase(java.util.Locale.ROOT).endsWith("/responses");
        String cleanUrl = ssrfGuard.normalizeAndValidateBaseUrl(rawUrl, allowLocal);

        String incomingKey = input.get("apiKey") instanceof String s ? s.trim() : "";
        boolean syncRequested = !Boolean.FALSE.equals(input.get("syncModels"));
        boolean isDraftCustom = isNewCustom && incomingKey.isEmpty() && !entry.noKeyNeeded && !syncRequested;

        if (!incomingKey.isEmpty()) {
            PresetProviders.validateKeyFormat(entry.id, incomingKey);
        } else if (!entry.noKeyNeeded && (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank()) && !isDraftCustom) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "首次配置该渠道请填写 API Key。");
        }

        String probeKey = !incomingKey.isEmpty()
                ? incomingKey
                : (entry.encryptedApiKey != null ? decryptKey(userId, entry) : "");
        boolean doSync = syncRequested && !isDraftCustom;

        Map<String, Object> verifiedBalance = null;
        String syncWarning = "";
        List<String> observed = List.of();

        if (doSync) {
            if ("DeepSeek".equals(entry.id)) {
                JsonNode bal = providerHttpClient.getJson(cleanUrl, "/user/balance", probeKey);
                verifiedBalance = verifyDeepSeekBalance(bal);
            }
            try {
                observed = extractModelIds(providerHttpClient.getJson(cleanUrl, "/models", probeKey));
            } catch (ApiException ex) {
                int st = ex.getStatus().value();
                if (entry.custom && st != 401 && st != 403) {
                    syncWarning = "该自定义接口未提供 /models 列表（HTTP " + st + "），后续可在工作区下拉框或下方模型筛选手动添加模型名称。";
                } else {
                    throw ex;
                }
            }
        }

        if (!incomingKey.isEmpty()) {
            entry.encryptedApiKey = cryptoService.encryptSecret(incomingKey, userId, entry.id);
            entry.keyHint = cryptoService.maskKeyHint(incomingKey);
        }
        entry.baseUrl = cleanUrl;
        if (hasThinkingMode) {
            entry.thinkingMode = explicitThinkingMode != null ? explicitThinkingMode : PresetProviders.THINKING_DEFAULT;
        }
        if (hasThinkingDialect) {
            entry.thinkingDialect = explicitThinkingDialect != null ? explicitThinkingDialect : PresetProviders.DIALECT_NONE;
        }
        if (hasApiProtocol) {
            entry.apiProtocol = explicitApiProtocol != null ? explicitApiProtocol : PresetProviders.PROTOCOL_OPENAI_CHAT;
        } else if (pastedResponsesEndpoint) {
            entry.apiProtocol = PresetProviders.PROTOCOL_OPENAI_RESPONSES;
        }
        if ((isNewCustom && !hasThinkingDialect)
                || (PresetProviders.DIALECT_NONE.equals(entry.thinkingDialect)
                    && !PresetProviders.THINKING_DEFAULT.equals(entry.thinkingMode))) {
            String inferred = PresetProviders.inferThinkingDialect(entry.id, cleanUrl);
            if (!PresetProviders.DIALECT_NONE.equals(inferred)) {
                entry.thinkingDialect = inferred;
            }
        }
        if (!isDraftCustom) {
            entry.verifiedAt = Instant.now().toString();
        }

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

        List<String> visible = resolveVisibleModels(entry);
        bundle.providers().put(entry.id, entry);
        bundle.deletedPresets().remove(entry.id);

        ProviderState curActive = bundle.providers().get(bundle.activeProviderId());
        String nextActiveProviderId = bundle.activeProviderId();
        String nextActiveModel = bundle.activeModel();
        if (!isEntryReady(curActive) || Boolean.TRUE.equals(input.get("activate"))) {
            nextActiveProviderId = entry.id;
            nextActiveModel = !visible.isEmpty() ? visible.get(0)
                    : (!entry.models.isEmpty() ? entry.models.get(0)
                    : (PresetProviders.ALL.containsKey(entry.id) ? PresetProviders.ALL.get(entry.id).defaultModel() : "default"));
        } else if (entry.id.equals(bundle.activeProviderId()) && !visible.isEmpty() && !visible.contains(bundle.activeModel())) {
            nextActiveModel = visible.get(0);
        } else if (entry.id.equals(bundle.activeProviderId()) && !entry.models.isEmpty() && !entry.models.contains(bundle.activeModel())) {
            nextActiveModel = entry.models.get(0);
        }

        persistProviderAndMeta(userId, entry, nextActiveProviderId, nextActiveModel, bundle.deletedPresets());

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("savedProviderId", entry.id);
        res.put("verifiedBalance", verifiedBalance);
        res.put("observedModelIds", observed);
        res.put("syncWarning", syncWarning);
        return res;
    }

    @Transactional
    public Map<String, Object> syncProviderModels(long userId, String providerId) {
        UserBundle bundle = loadUserBundle(userId);
        String targetId = (providerId == null || providerId.isBlank()) ? bundle.activeProviderId() : providerId.trim();
        ProviderState entry = bundle.providers().get(targetId);
        if (entry == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "供应商渠道不存在。");
        }
        if (!entry.noKeyNeeded && (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "渠道「" + entry.name + "」尚未配置密钥。");
        }

        String apiKey = decryptKey(userId, entry);
        List<String> observed = extractModelIds(providerHttpClient.getJson(entry.baseUrl, "/models", apiKey));
        if (observed.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "未能从「" + entry.name + "」读取到模型列表，可在工作区下拉框或设置里手动添加模型 ID 使用。");
        }

        entry.models = new ArrayList<>(observed);
        if (entry.selectedModels != null) {
            Set<String> obsSet = new LinkedHashSet<>(observed);
            entry.selectedModels = entry.selectedModels.stream().filter(obsSet::contains).toList();
        } else {
            entry.selectedModels = PresetProviders.filterDefaultChatModels(observed);
        }
        if (entry.verifiedAt == null) {
            entry.verifiedAt = Instant.now().toString();
        }

        List<String> visible = resolveVisibleModels(entry);
        String nextActiveModel = bundle.activeModel();
        if (entry.id.equals(bundle.activeProviderId()) && !visible.isEmpty() && !visible.contains(nextActiveModel)) {
            nextActiveModel = visible.get(0);
        }

        persistProviderAndMeta(userId, entry, bundle.activeProviderId(), nextActiveModel, null);

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("syncedProviderId", entry.id);
        res.put("observedModelIds", observed);
        return res;
    }

    @Transactional
    public Map<String, Object> clearProviderOrDelete(long userId, String id, String action) {
        String effectiveAction = (action == null || action.isBlank()) ? "clearKey" : action;
        UserBundle bundle = loadUserBundle(userId);
        boolean allowLocal = properties.guard().allowLocalHttp();

        if ("restore".equals(effectiveAction)) {
            PresetProviders.Preset conf = PresetProviders.ALL.get(id);
            if (conf == null || "Custom".equals(id) || (!allowLocal && conf.noKeyNeeded())) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "所选预设供应商不存在或当前模式不可用。");
            }
            bundle.deletedPresets().remove(id);
            saveDeletedPresets(userId, bundle.deletedPresets());
            return getStatus(userId);
        }

        ProviderState entry = bundle.providers().get(id);
        if (entry == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "所选供应商渠道不存在。");
        }

        if ("delete".equals(effectiveAction)) {
            if (bundle.providers().size() <= 1) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "至少保留 1 个供应商渠道。");
            }
            bundle.providers().remove(id);
            if (PresetProviders.ALL.containsKey(id) && !"Custom".equals(id)) {
                bundle.deletedPresets().add(id);
            }
            repository.deleteProvider(userId, id);
        } else {
            entry.encryptedApiKey = null;
            entry.keyHint = "";
            entry.verifiedAt = null;
            entry.models = new ArrayList<>();
            entry.selectedModels = null;
            repository.upsertProvider(userId, entry.toRow());
        }

        String nextActiveProviderId = bundle.activeProviderId();
        String nextActiveModel = bundle.activeModel();
        if (!isEntryReady(bundle.providers().get(nextActiveProviderId))) {
            ProviderState nextReady = bundle.providers().values().stream().filter(this::isEntryReady).findFirst().orElse(null);
            if (nextReady != null) {
                nextActiveProviderId = nextReady.id;
                List<String> visible = resolveVisibleModels(nextReady);
                nextActiveModel = !visible.isEmpty() ? visible.get(0)
                        : (!nextReady.models.isEmpty() ? nextReady.models.get(0) : PresetProviders.DEFAULT_MODEL);
            } else {
                ProviderState firstLeft = bundle.providers().values().stream().findFirst().orElse(null);
                nextActiveProviderId = firstLeft != null ? firstLeft.id : "DeepSeek";
                nextActiveModel = (firstLeft != null && !firstLeft.models.isEmpty()) ? firstLeft.models.get(0) : PresetProviders.DEFAULT_MODEL;
            }
        }

        repository.upsertUserMeta(userId, META_ACTIVE_PROVIDER, nextActiveProviderId);
        repository.upsertUserMeta(userId, META_ACTIVE_MODEL, nextActiveModel);
        saveDeletedPresets(userId, bundle.deletedPresets());
        return getStatus(userId);
    }

    @Transactional
    public Map<String, Object> setActiveModel(long userId, String providerId, String model) {
        UserBundle bundle = loadUserBundle(userId);
        String pid = (providerId != null && !providerId.isBlank()) ? providerId.trim() : bundle.activeProviderId();
        ProviderState entry = bundle.providers().get(pid);
        if (!isEntryReady(entry)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "所选模型所属的供应商渠道尚未配置或未就绪。");
        }
        String cleanModel = model == null ? "" : model.trim();
        if (cleanModel.isEmpty() || cleanModel.length() > 120 || cleanModel.indexOf('\0') >= 0
                || cleanModel.indexOf('\r') >= 0 || cleanModel.indexOf('\n') >= 0) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "模型名称须为 1 到 120 个字符的有效标识。");
        }
        if (!entry.models.contains(cleanModel)) {
            entry.models = new ArrayList<>(entry.models);
            entry.models.add(cleanModel);
        }
        if (entry.selectedModels != null && !entry.selectedModels.contains(cleanModel)) {
            entry.selectedModels = new ArrayList<>(entry.selectedModels);
            entry.selectedModels.add(cleanModel);
        }

        persistProviderAndMeta(userId, entry, entry.id, cleanModel, null);
        return getStatus(userId);
    }

    @Transactional
    public Map<String, Object> updateGuard(long userId, BigDecimal dailyLimitCny) {
        if (dailyLimitCny != null && (dailyLimitCny.compareTo(BigDecimal.ZERO) < 0 || dailyLimitCny.compareTo(BigDecimal.valueOf(1000)) > 0)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "每日防刷上限须为空或 0 到 1000 之间的有效数字。");
        }
        repository.updateDailyLimit(userId, dailyLimitCny);
        return getStatus(userId);
    }

    public Map<String, Object> unlockStaleLock(long userId) {
        lockService.clearStaleLock(userId);
        return getStatus(userId);
    }

    /**
     * Resolves and decrypts the active provider credentials for an outbound AI call.
     * Never logs the plaintext API key.
     */
    public ResolvedLlmConfig resolveActiveLlmConfig(long userId) {
        UserBundle bundle = loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(bundle.activeProviderId());
        if (!isEntryReady(entry)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请先连接并验证模型密钥。");
        }
        boolean allowLocal = properties.guard().allowLocalHttp();
        String cleanBaseUrl = ssrfGuard.normalizeAndValidateBaseUrl(entry.baseUrl, allowLocal);
        String apiKey = decryptKey(userId, entry);
        String model = (bundle.activeModel() != null && !bundle.activeModel().isBlank())
                ? bundle.activeModel()
                : (!entry.models.isEmpty() ? entry.models.get(0) : PresetProviders.DEFAULT_MODEL);
        return new ResolvedLlmConfig(
                entry.id,
                entry.name,
                cleanBaseUrl,
                model,
                apiKey,
                PresetProviders.normalizeThinkingMode(entry.thinkingMode, PresetProviders.THINKING_DEFAULT),
                PresetProviders.normalizeThinkingDialect(entry.thinkingDialect, PresetProviders.DIALECT_NONE),
                PresetProviders.normalizeApiProtocol(entry.apiProtocol, PresetProviders.PROTOCOL_OPENAI_CHAT)
        );
    }

    /**
     * Resolves decrypted credentials for any specific user-configured provider (e.g. for custom Embedding API).
     * Returns null if provider does not exist or is not ready (key cleared / unverified).
     */
    public ResolvedProviderCredential resolveProviderCredential(long userId, String providerId) {
        if (providerId == null || providerId.isBlank()) {
            return null;
        }
        UserBundle bundle = loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(providerId.trim());
        if (!isEntryReady(entry)) {
            return null;
        }
        boolean allowLocal = properties.guard().allowLocalHttp();
        String cleanBaseUrl = ssrfGuard.normalizeAndValidateBaseUrl(entry.baseUrl, allowLocal);
        String apiKey = decryptKey(userId, entry);
        return new ResolvedProviderCredential(
                entry.id,
                entry.name,
                cleanBaseUrl,
                apiKey,
                entry.noKeyNeeded,
                new ArrayList<>(entry.models),
                PresetProviders.normalizeThinkingMode(entry.thinkingMode, PresetProviders.THINKING_DEFAULT),
                PresetProviders.normalizeThinkingDialect(entry.thinkingDialect, PresetProviders.DIALECT_NONE),
                PresetProviders.normalizeApiProtocol(entry.apiProtocol, PresetProviders.PROTOCOL_OPENAI_CHAT)
        );
    }

    public List<ProviderCatalogInfo> listProviderCatalogs(long userId) {
        UserBundle bundle = loadUserBundle(userId);
        List<ProviderCatalogInfo> out = new ArrayList<>();
        for (ProviderState entry : bundle.providers().values()) {
            out.add(new ProviderCatalogInfo(
                    entry.id,
                    entry.name,
                    isEntryReady(entry),
                    entry.noKeyNeeded,
                    new ArrayList<>(entry.models)
            ));
        }
        return out;
    }

    private UserBundle loadUserBundle(long userId) {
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

    private void persistProviderAndMeta(long userId, ProviderState entry, String activeProviderId, String activeModel, Set<String> deletedPresets) {
        repository.upsertProvider(userId, entry.toRow());
        repository.upsertUserMeta(userId, META_ACTIVE_PROVIDER, activeProviderId);
        repository.upsertUserMeta(userId, META_ACTIVE_MODEL, activeModel);
        if (deletedPresets != null) {
            saveDeletedPresets(userId, deletedPresets);
        }
    }

    private void saveDeletedPresets(long userId, Set<String> deletedPresets) {
        try {
            repository.upsertUserMeta(userId, META_DELETED_PRESETS, objectMapper.writeValueAsString(new ArrayList<>(deletedPresets)));
        } catch (Exception ex) {
            repository.upsertUserMeta(userId, META_DELETED_PRESETS, "[]");
        }
    }

    private Set<String> parseDeletedPresets(String rawJson) {
        if (rawJson == null || rawJson.isBlank()) return new LinkedHashSet<>();
        try {
            return new LinkedHashSet<>(objectMapper.readValue(rawJson, LIST_STRING_TYPE));
        } catch (Exception ex) {
            return new LinkedHashSet<>();
        }
    }

    private boolean isEntryReady(ProviderState entry) {
        if (entry == null) return false;
        if (entry.noKeyNeeded) {
            return entry.verifiedAt != null && !entry.verifiedAt.isBlank() && !entry.baseUrl.isBlank();
        }
        return entry.encryptedApiKey != null && !entry.encryptedApiKey.isBlank()
                && entry.verifiedAt != null && !entry.verifiedAt.isBlank();
    }

    private String decryptKey(long userId, ProviderState entry) {
        if (entry.noKeyNeeded && (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank())) {
            return "";
        }
        if (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请先在设置页为当前渠道保存专用 API 密钥。");
        }
        return cryptoService.decryptSecret(entry.encryptedApiKey, userId, entry.id);
    }

    private List<Map<String, Object>> toPublicProviders(Map<String, ProviderState> map) {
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

    private List<Map<String, Object>> toPublicDeletedPresets(Set<String> deleted) {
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

    private static List<String> resolveVisibleModels(ProviderState p) {
        if (p.selectedModels != null) {
            return new ArrayList<>(p.selectedModels);
        }
        return new ArrayList<>(p.models);
    }

    private static Map<String, Object> describeAvailability(boolean configured, Map<String, Object> usageSummary, Map<String, Object> lockInfo) {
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

    private static Map<String, Object> verifyDeepSeekBalance(JsonNode balance) {
        JsonNode infos = balance.path("balance_infos");
        JsonNode cny = null;
        if (infos.isArray()) {
            for (JsonNode entry : infos) {
                if ("CNY".equals(entry.path("currency").asText())) {
                    cny = entry;
                    break;
                }
            }
        }
        Double granted = parseDecimalField(cny == null ? null : cny.path("granted_balance"));
        Double topped = parseDecimalField(cny == null ? null : cny.path("topped_up_balance"));
        if (!balance.path("is_available").asBoolean(false) || cny == null || granted == null || topped == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "无法确认可用余额，已暂停模型生成。");
        }
        double total = granted + topped;
        if (total < PresetProviders.MIN_ACCOUNT_BALANCE_CNY) {
            throw new ApiException(HttpStatus.BAD_REQUEST, String.format("可用账户余额不足 ¥%.2f，已停止，不会自动充值。", PresetProviders.MIN_ACCOUNT_BALANCE_CNY));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("grantedCny", granted);
        out.put("toppedUpCny", topped);
        return out;
    }

    private static Double parseDecimalField(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull()) return null;
        String text = node.asText("").trim();
        if (!text.matches("^\\d+(?:\\.\\d+)?$")) return null;
        return Double.parseDouble(text);
    }

    private static List<String> extractModelIds(JsonNode payload) {
        Set<String> seen = new LinkedHashSet<>();
        JsonNode data = payload.path("data");
        if (data.isArray()) {
            for (JsonNode item : data) {
                String id = item.path("id").asText("").trim();
                if (!id.isEmpty()) seen.add(id);
            }
        } else {
            JsonNode models = payload.path("models");
            if (models.isArray()) {
                for (JsonNode item : models) {
                    String id = item.path("name").asText("").trim();
                    if (id.isEmpty()) id = item.path("id").asText("").trim();
                    if (!id.isEmpty()) seen.add(id);
                }
            }
        }
        return new ArrayList<>(seen);
    }

    private record UserBundle(
            Map<String, ProviderState> providers,
            Set<String> deletedPresets,
            String activeProviderId,
            String activeModel
    ) {
    }

    private static final class ProviderState {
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

    public record ResolvedLlmConfig(
            String providerId,
            String providerName,
            String baseUrl,
            String model,
            String apiKey,
            String thinkingMode,
            String thinkingDialect,
            String apiProtocol
    ) {
        public ResolvedLlmConfig(String providerId, String providerName, String baseUrl, String model, String apiKey) {
            this(providerId, providerName, baseUrl, model, apiKey, PresetProviders.THINKING_DEFAULT, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedLlmConfig(String providerId, String providerName, String baseUrl, String model, String apiKey, String thinkingMode) {
            this(providerId, providerName, baseUrl, model, apiKey, thinkingMode, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedLlmConfig(String providerId, String providerName, String baseUrl, String model, String apiKey, String thinkingMode, String thinkingDialect) {
            this(providerId, providerName, baseUrl, model, apiKey, thinkingMode, thinkingDialect, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }
    }

    public record ResolvedProviderCredential(
            String providerId,
            String providerName,
            String baseUrl,
            String apiKey,
            boolean noKeyNeeded,
            List<String> models,
            String thinkingMode,
            String thinkingDialect,
            String apiProtocol
    ) {
        public ResolvedProviderCredential(
                String providerId,
                String providerName,
                String baseUrl,
                String apiKey,
                boolean noKeyNeeded,
                List<String> models
        ) {
            this(providerId, providerName, baseUrl, apiKey, noKeyNeeded, models, PresetProviders.THINKING_DEFAULT, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedProviderCredential(
                String providerId,
                String providerName,
                String baseUrl,
                String apiKey,
                boolean noKeyNeeded,
                List<String> models,
                String thinkingMode
        ) {
            this(providerId, providerName, baseUrl, apiKey, noKeyNeeded, models, thinkingMode, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedProviderCredential(
                String providerId,
                String providerName,
                String baseUrl,
                String apiKey,
                boolean noKeyNeeded,
                List<String> models,
                String thinkingMode,
                String thinkingDialect
        ) {
            this(providerId, providerName, baseUrl, apiKey, noKeyNeeded, models, thinkingMode, thinkingDialect, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }
    }

    public record ProviderCatalogInfo(
            String id,
            String name,
            boolean ready,
            boolean noKeyNeeded,
            List<String> models
    ) {
    }
}
