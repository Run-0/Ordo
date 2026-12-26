package com.ordo.modules.connection.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.CryptoService;
import com.ordo.common.OrdoProperties;
import com.ordo.common.SsrfGuard;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.model.PresetProviders;
import com.ordo.modules.connection.service.ProviderStateStore.ProviderState;
import com.ordo.modules.connection.service.ProviderStateStore.UserBundle;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

@Service
public class ConnectionService {

    private final ConnectionRepository repository;
    private final CryptoService cryptoService;
    private final SsrfGuard ssrfGuard;
    private final AiConcurrencyLockService lockService;
    private final AiDailyBudgetService budgetService;
    private final OrdoProperties properties;
    private final ProviderStateStore stateStore;
    private final ProviderProbeSupport probeSupport;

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
        this.lockService = lockService;
        this.budgetService = budgetService;
        this.properties = properties;
        this.stateStore = new ProviderStateStore(repository, cryptoService, properties, objectMapper);
        this.probeSupport = new ProviderProbeSupport(providerHttpClient);
    }

    public Map<String, Object> getStatus(long userId) {
        String dayKey = budgetService.currentDbDayKey();
        Map<String, Object> usageSummary = repository.getUsageSummary(userId, dayKey);
        UserBundle bundle = stateStore.loadUserBundle(userId);

        ProviderState activeEntry = bundle.providers().get(bundle.activeProviderId());
        if (activeEntry == null && !bundle.providers().isEmpty()) {
            activeEntry = bundle.providers().values().iterator().next();
        }
        List<ProviderState> readyList = bundle.providers().values().stream().filter(stateStore::isEntryReady).toList();
        boolean configured = stateStore.isEntryReady(activeEntry) || !readyList.isEmpty();
        ProviderState displayEntry = stateStore.isEntryReady(activeEntry)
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
        Map<String, Object> availability = ProviderStateStore.describeAvailability(configured, usageSummary, lockInfo);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("configured", configured);
        result.put("provider", displayEntry != null ? displayEntry.id : "DeepSeek");
        result.put("providerId", displayEntry != null ? displayEntry.id : "DeepSeek");
        result.put("providerName", displayEntry != null ? displayEntry.name : "DeepSeek");
        result.put("model", effectiveModel);
        result.put("baseUrl", displayEntry != null ? displayEntry.baseUrl : PresetProviders.DEFAULT_API);
        result.put("lastVerifiedAt", displayEntry != null ? displayEntry.verifiedAt : null);
        result.put("providers", stateStore.toPublicProviders(bundle.providers()));
        result.put("deletedPresets", stateStore.toPublicDeletedPresets(bundle.deletedPresets()));
        result.put("usageSummary", usageSummary);
        result.put("availability", availability);
        return result;
    }

    public Map<String, Object> probeBalance(long userId) {
        UserBundle bundle = stateStore.loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(bundle.activeProviderId());
        if (entry == null) {
            entry = bundle.providers().get("DeepSeek");
        }
        boolean ready = stateStore.isEntryReady(entry);
        String apiKey = (ready && "DeepSeek".equals(entry.id)) ? stateStore.decryptKey(userId, entry) : "";
        return probeSupport.probeBalance(entry, ready, apiKey);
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
            verifiedBalance = probeSupport.fetchAndVerifyDeepSeekBalance(baseUrl, apiKey);
            observedModels = probeSupport.fetchModelIds(baseUrl, "/models", apiKey);
            if (!observedModels.contains(model)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "当前账号可用模型列表中没有已配置型号（" + model + "），未保存密钥。");
            }
        } else {
            observedModels = probeSupport.fetchModelIds(baseUrl, preset.probePath(), apiKey);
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
        repository.upsertUserMeta(userId, ProviderStateStore.META_ACTIVE_PROVIDER, provider);
        repository.upsertUserMeta(userId, ProviderStateStore.META_ACTIVE_MODEL, model);

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("verifiedBalance", verifiedBalance);
        res.put("observedModelIds", observedModels);
        return res;
    }

    @Transactional
    public Map<String, Object> saveProvider(long userId, Map<String, Object> input) {
        List<String> explicitModels = input.containsKey("models") && input.get("models") != null
                ? PresetProviders.validateModelArrayInput(input.get("models"), "模型列表") : null;
        boolean hasSelectedKey = input.containsKey("selectedModels");
        List<String> explicitSelected = !hasSelectedKey ? null
                : (input.get("selectedModels") == null ? null : PresetProviders.validateModelArrayInput(input.get("selectedModels"), "可见模型列表"));

        boolean hasThinkingMode = input.containsKey("thinkingMode");
        String explicitThinkingMode = ProviderStateStore.parseValidatedOption(
                input.get("thinkingMode"), PresetProviders.VALID_THINKING_MODES, false, "深度思考控制参数无效。"
        );
        boolean hasThinkingDialect = input.containsKey("thinkingDialect");
        String explicitThinkingDialect = ProviderStateStore.parseValidatedOption(
                input.get("thinkingDialect"), PresetProviders.VALID_THINKING_DIALECTS, false, "深度思考协议方言参数无效。"
        );
        boolean hasApiProtocol = input.containsKey("apiProtocol");
        String explicitApiProtocol = ProviderStateStore.parseValidatedOption(
                input.get("apiProtocol"), PresetProviders.VALID_API_PROTOCOLS, true, "接口协议参数无效。"
        );

        UserBundle bundle = stateStore.loadUserBundle(userId);
        String rawId = input.get("id") instanceof String s ? s.trim() : "";
        boolean isNewCustom = Boolean.TRUE.equals(input.get("custom"))
                && (rawId.isEmpty() || !bundle.providers().containsKey(rawId));
        boolean allowLocal = properties.guard().allowLocalHttp();

        ProviderState entry = ProviderStateStore.resolveTargetProvider(
                bundle, input, rawId, isNewCustom, allowLocal,
                explicitThinkingMode, explicitThinkingDialect, explicitApiProtocol
        );

        String rawUrl = input.get("baseUrl") instanceof String s ? s : entry.baseUrl;
        boolean pastedResponsesEndpoint = rawUrl != null
                && rawUrl.trim().replaceAll("/+$", "").toLowerCase(Locale.ROOT).endsWith("/responses");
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
                : (entry.encryptedApiKey != null ? stateStore.decryptKey(userId, entry) : "");
        boolean doSync = syncRequested && !isDraftCustom;

        Map<String, Object> verifiedBalance = null;
        String syncWarning = "";
        List<String> observed = List.of();
        if (doSync) {
            if ("DeepSeek".equals(entry.id)) {
                verifiedBalance = probeSupport.fetchAndVerifyDeepSeekBalance(cleanUrl, probeKey);
            }
            try {
                observed = probeSupport.fetchModelIds(cleanUrl, "/models", probeKey);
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
        if (hasThinkingMode) entry.thinkingMode = explicitThinkingMode != null ? explicitThinkingMode : PresetProviders.THINKING_DEFAULT;
        if (hasThinkingDialect) entry.thinkingDialect = explicitThinkingDialect != null ? explicitThinkingDialect : PresetProviders.DIALECT_NONE;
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

        ProviderStateStore.mergeProviderModels(entry, observed, explicitModels, hasSelectedKey, explicitSelected);

        List<String> visible = ProviderStateStore.resolveVisibleModels(entry);
        bundle.providers().put(entry.id, entry);
        bundle.deletedPresets().remove(entry.id);

        ProviderState curActive = bundle.providers().get(bundle.activeProviderId());
        String nextActiveProviderId = bundle.activeProviderId();
        String nextActiveModel = bundle.activeModel();
        if (!stateStore.isEntryReady(curActive) || Boolean.TRUE.equals(input.get("activate"))) {
            nextActiveProviderId = entry.id;
            nextActiveModel = !visible.isEmpty() ? visible.get(0)
                    : (!entry.models.isEmpty() ? entry.models.get(0)
                    : (PresetProviders.ALL.containsKey(entry.id) ? PresetProviders.ALL.get(entry.id).defaultModel() : "default"));
        } else if (entry.id.equals(bundle.activeProviderId()) && !visible.isEmpty() && !visible.contains(bundle.activeModel())) {
            nextActiveModel = visible.get(0);
        } else if (entry.id.equals(bundle.activeProviderId()) && !entry.models.isEmpty() && !entry.models.contains(bundle.activeModel())) {
            nextActiveModel = entry.models.get(0);
        }

        stateStore.persistProviderAndMeta(userId, entry, nextActiveProviderId, nextActiveModel, bundle.deletedPresets());

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("savedProviderId", entry.id);
        res.put("verifiedBalance", verifiedBalance);
        res.put("observedModelIds", observed);
        res.put("syncWarning", syncWarning);
        return res;
    }

    @Transactional
    public Map<String, Object> syncProviderModels(long userId, String providerId) {
        UserBundle bundle = stateStore.loadUserBundle(userId);
        String targetId = (providerId == null || providerId.isBlank()) ? bundle.activeProviderId() : providerId.trim();
        ProviderState entry = bundle.providers().get(targetId);
        if (entry == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "供应商渠道不存在。");
        }
        if (!entry.noKeyNeeded && (entry.encryptedApiKey == null || entry.encryptedApiKey.isBlank())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "渠道「" + entry.name + "」尚未配置密钥。");
        }

        String apiKey = stateStore.decryptKey(userId, entry);
        List<String> observed = probeSupport.fetchModelIds(entry.baseUrl, "/models", apiKey);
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

        List<String> visible = ProviderStateStore.resolveVisibleModels(entry);
        String nextActiveModel = bundle.activeModel();
        if (entry.id.equals(bundle.activeProviderId()) && !visible.isEmpty() && !visible.contains(nextActiveModel)) {
            nextActiveModel = visible.get(0);
        }

        stateStore.persistProviderAndMeta(userId, entry, bundle.activeProviderId(), nextActiveModel, null);

        Map<String, Object> res = new LinkedHashMap<>(getStatus(userId));
        res.put("syncedProviderId", entry.id);
        res.put("observedModelIds", observed);
        return res;
    }

    @Transactional
    public Map<String, Object> clearProviderOrDelete(long userId, String id, String action) {
        String effectiveAction = (action == null || action.isBlank()) ? "clearKey" : action;
        UserBundle bundle = stateStore.loadUserBundle(userId);
        boolean allowLocal = properties.guard().allowLocalHttp();

        if ("restore".equals(effectiveAction)) {
            PresetProviders.Preset conf = PresetProviders.ALL.get(id);
            if (conf == null || "Custom".equals(id) || (!allowLocal && conf.noKeyNeeded())) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "所选预设供应商不存在或当前模式不可用。");
            }
            bundle.deletedPresets().remove(id);
            stateStore.saveDeletedPresets(userId, bundle.deletedPresets());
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
        if (!stateStore.isEntryReady(bundle.providers().get(nextActiveProviderId))) {
            ProviderState nextReady = bundle.providers().values().stream().filter(stateStore::isEntryReady).findFirst().orElse(null);
            if (nextReady != null) {
                nextActiveProviderId = nextReady.id;
                List<String> visible = ProviderStateStore.resolveVisibleModels(nextReady);
                nextActiveModel = !visible.isEmpty() ? visible.get(0)
                        : (!nextReady.models.isEmpty() ? nextReady.models.get(0) : PresetProviders.DEFAULT_MODEL);
            } else {
                ProviderState firstLeft = bundle.providers().values().stream().findFirst().orElse(null);
                nextActiveProviderId = firstLeft != null ? firstLeft.id : "DeepSeek";
                nextActiveModel = (firstLeft != null && !firstLeft.models.isEmpty()) ? firstLeft.models.get(0) : PresetProviders.DEFAULT_MODEL;
            }
        }

        repository.upsertUserMeta(userId, ProviderStateStore.META_ACTIVE_PROVIDER, nextActiveProviderId);
        repository.upsertUserMeta(userId, ProviderStateStore.META_ACTIVE_MODEL, nextActiveModel);
        stateStore.saveDeletedPresets(userId, bundle.deletedPresets());
        return getStatus(userId);
    }

    @Transactional
    public Map<String, Object> setActiveModel(long userId, String providerId, String model) {
        UserBundle bundle = stateStore.loadUserBundle(userId);
        String pid = (providerId != null && !providerId.isBlank()) ? providerId.trim() : bundle.activeProviderId();
        ProviderState entry = bundle.providers().get(pid);
        if (!stateStore.isEntryReady(entry)) {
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

        stateStore.persistProviderAndMeta(userId, entry, entry.id, cleanModel, null);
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
        UserBundle bundle = stateStore.loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(bundle.activeProviderId());
        if (!stateStore.isEntryReady(entry)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请先连接并验证模型密钥。");
        }
        boolean allowLocal = properties.guard().allowLocalHttp();
        String cleanBaseUrl = ssrfGuard.normalizeAndValidateBaseUrl(entry.baseUrl, allowLocal);
        String apiKey = stateStore.decryptKey(userId, entry);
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
        UserBundle bundle = stateStore.loadUserBundle(userId);
        ProviderState entry = bundle.providers().get(providerId.trim());
        if (!stateStore.isEntryReady(entry)) {
            return null;
        }
        boolean allowLocal = properties.guard().allowLocalHttp();
        String cleanBaseUrl = ssrfGuard.normalizeAndValidateBaseUrl(entry.baseUrl, allowLocal);
        String apiKey = stateStore.decryptKey(userId, entry);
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
        UserBundle bundle = stateStore.loadUserBundle(userId);
        List<ProviderCatalogInfo> out = new ArrayList<>();
        for (ProviderState entry : bundle.providers().values()) {
            out.add(new ProviderCatalogInfo(
                    entry.id,
                    entry.name,
                    stateStore.isEntryReady(entry),
                    entry.noKeyNeeded,
                    new ArrayList<>(entry.models)
            ));
        }
        return out;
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
                String providerId, String providerName, String baseUrl, String apiKey,
                boolean noKeyNeeded, List<String> models
        ) {
            this(providerId, providerName, baseUrl, apiKey, noKeyNeeded, models, PresetProviders.THINKING_DEFAULT, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedProviderCredential(
                String providerId, String providerName, String baseUrl, String apiKey,
                boolean noKeyNeeded, List<String> models, String thinkingMode
        ) {
            this(providerId, providerName, baseUrl, apiKey, noKeyNeeded, models, thinkingMode, PresetProviders.DIALECT_NONE, PresetProviders.PROTOCOL_OPENAI_CHAT);
        }

        public ResolvedProviderCredential(
                String providerId, String providerName, String baseUrl, String apiKey,
                boolean noKeyNeeded, List<String> models, String thinkingMode, String thinkingDialect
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
