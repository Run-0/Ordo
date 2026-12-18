package com.ordo.modules.connection.service;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import com.ordo.gateway.PythonRagClient;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.model.PresetProviders;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Manages per-user text embedding model configuration (built-in free bge-small-zh-v1.5 or BYOK external API),
 * connectivity probing with automatic dimension detection, usage logging, and background knowledge-base re-indexing.
 */
@Service
public class EmbeddingService {

    private static final Logger log = LoggerFactory.getLogger(EmbeddingService.class);

    public static final String META_EMBEDDING_MODE = "embedding_mode";
    public static final String META_EMBEDDING_PROVIDER_ID = "embedding_provider_id";
    public static final String META_EMBEDDING_MODEL = "embedding_model";
    public static final String META_EMBEDDING_DIM = "embedding_dim";
    public static final String META_EMBEDDING_REQUESTED_DIM = "embedding_requested_dim";
    public static final String META_EMBEDDING_VERIFIED_AT = "embedding_verified_at";

    private final ConnectionService connectionService;
    private final ConnectionRepository repository;
    private final PythonRagClient pythonRagClient;
    private final AiDailyBudgetService budgetService;
    private final OrdoProperties properties;
    private final EmbeddingReindexWorker reindexWorker;

    public EmbeddingService(
            ConnectionService connectionService,
            ConnectionRepository repository,
            PythonRagClient pythonRagClient,
            AiDailyBudgetService budgetService,
            OrdoProperties properties,
            EmbeddingReindexWorker reindexWorker
    ) {
        this.connectionService = connectionService;
        this.repository = repository;
        this.pythonRagClient = pythonRagClient;
        this.budgetService = budgetService;
        this.properties = properties;
        this.reindexWorker = reindexWorker;
    }

    public ResolvedEmbeddingConfig resolveActiveEmbeddingConfig(long userId) {
        Map<String, String> meta = repository.getUserMeta(userId);
        String rawMode = meta.getOrDefault(META_EMBEDDING_MODE, "builtin").trim().toLowerCase();
        if (!"custom".equals(rawMode)) {
            return new ResolvedEmbeddingConfig(
                    "builtin",
                    "builtin",
                    "内置免费模型",
                    "",
                    PresetProviders.BUILTIN_EMBEDDING_MODEL,
                    "",
                    PresetProviders.BUILTIN_EMBEDDING_DIM,
                    null,
                    properties.guard().allowLocalHttp(),
                    true,
                    false,
                    "",
                    meta.get(META_EMBEDDING_VERIFIED_AT)
            );
        }

        String providerId = meta.getOrDefault(META_EMBEDDING_PROVIDER_ID, "").trim();
        String model = meta.getOrDefault(META_EMBEDDING_MODEL, "").trim();
        int dim = parsePositiveInt(meta.get(META_EMBEDDING_DIM), 0);
        int reqDimInt = parsePositiveInt(meta.get(META_EMBEDDING_REQUESTED_DIM), 0);
        Integer requestedDim = reqDimInt > 0 ? reqDimInt : null;
        String verifiedAt = meta.get(META_EMBEDDING_VERIFIED_AT);

        if (providerId.isEmpty() || model.isEmpty()) {
            return new ResolvedEmbeddingConfig(
                    "custom",
                    providerId,
                    providerId,
                    "",
                    model,
                    "",
                    dim,
                    requestedDim,
                    properties.guard().allowLocalHttp(),
                    false,
                    true,
                    "当前外部向量化配置不完整，请重新选择渠道与模型，或一键切回内置免费模型。",
                    verifiedAt
            );
        }

        ConnectionService.ResolvedProviderCredential cred = connectionService.resolveProviderCredential(userId, providerId);
        if (cred == null) {
            return new ResolvedEmbeddingConfig(
                    "custom",
                    providerId,
                    providerId,
                    "",
                    model,
                    "",
                    dim,
                    requestedDim,
                    properties.guard().allowLocalHttp(),
                    false,
                    true,
                    "向量化绑定的供应商渠道（" + providerId + "）已被删除或已清除密钥，请重新配置或一键切回内置免费模型。",
                    verifiedAt
            );
        }

        return new ResolvedEmbeddingConfig(
                "custom",
                cred.providerId(),
                cred.providerName(),
                cred.baseUrl(),
                model,
                cred.apiKey() == null ? "" : cred.apiKey(),
                dim,
                requestedDim,
                properties.guard().allowLocalHttp(),
                cred.noKeyNeeded(),
                false,
                "",
                verifiedAt
        );
    }

    /**
     * Returns internal payload for Python RAG/workflow endpoints, or null for default built-in fastembed.
     * When a user's custom embedding provider became invalid, returns mode="disabled" so search degrades to BM25 cleanly.
     */
    public Map<String, Object> resolveInternalPayload(long userId) {
        ResolvedEmbeddingConfig cfg = resolveActiveEmbeddingConfig(userId);
        if ("builtin".equals(cfg.mode())) {
            return null;
        }
        if (cfg.providerInvalid()) {
            return Map.of("mode", "disabled");
        }
        return cfg.toInternalPayload();
    }

    public Map<String, Object> getEmbeddingStatus(long userId) {
        ResolvedEmbeddingConfig cfg = resolveActiveEmbeddingConfig(userId);
        List<ConnectionService.ProviderCatalogInfo> catalogs = connectionService.listProviderCatalogs(userId);
        Map<String, List<String>> candidatesByProvider = new LinkedHashMap<>();
        for (ConnectionService.ProviderCatalogInfo info : catalogs) {
            candidatesByProvider.put(
                    info.id(),
                    PresetProviders.filterEmbeddingCandidateModels(info.id(), info.models())
            );
        }

        String expectedModel = "custom".equals(cfg.mode()) && !cfg.model().isBlank()
                ? cfg.model()
                : PresetProviders.BUILTIN_EMBEDDING_MODEL;
        int expectedDim = cfg.dimension() > 0 ? cfg.dimension() : PresetProviders.BUILTIN_EMBEDDING_DIM;
        Map<String, Object> indexStats = repository.getSourceIndexStats(userId, expectedModel, expectedDim);
        Map<String, Object> reindexJob = reindexWorker.getProgressSnapshot(userId);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("mode", cfg.mode());
        out.put("providerId", cfg.providerId());
        out.put("providerName", cfg.providerName());
        out.put("model", cfg.model());
        out.put("dimension", cfg.dimension());
        out.put("requestedDimension", cfg.requestedDimension());
        out.put("verifiedAt", cfg.verifiedAt());
        out.put("builtinModel", PresetProviders.BUILTIN_EMBEDDING_MODEL);
        out.put("builtinDimension", PresetProviders.BUILTIN_EMBEDDING_DIM);
        out.put("providerInvalid", cfg.providerInvalid());
        out.put("warning", cfg.invalidReason());
        out.put("candidateModelsByProvider", candidatesByProvider);
        out.put("indexStats", indexStats);
        out.put("reindexJob", reindexJob);
        return out;
    }

    public Map<String, Object> probeEmbedding(long userId, Map<String, Object> input) {
        TargetSpec target = parseAndValidateTarget(userId, input);
        ProbeOutcome probe = executeProbe(userId, target);
        ResolvedEmbeddingConfig current = resolveActiveEmbeddingConfig(userId);
        Map<String, Object> stats = repository.getSourceIndexStats(userId, current.model(), current.dimension());
        int totalSources = ((Number) stats.getOrDefault("totalSources", 0)).intValue();
        boolean configChanged = !target.mode().equals(current.mode())
                || !target.model().equals(current.model())
                || ("custom".equals(target.mode()) && !target.providerId().equals(current.providerId()))
                || probe.dimension() != current.dimension();

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("mode", target.mode());
        out.put("providerId", target.providerId());
        out.put("providerName", target.providerName());
        out.put("model", target.model());
        out.put("dimension", probe.dimension());
        out.put("requestedDimension", target.requestedDimension());
        out.put("latencyMs", probe.latencyMs());
        out.put("totalTokens", probe.totalTokens());
        out.put("estimatedCny", probe.estimatedCny());
        out.put("totalSources", totalSources);
        out.put("requiresReindex", configChanged && totalSources > 0);
        return out;
    }

    @Transactional
    public Map<String, Object> saveEmbeddingConfig(long userId, Map<String, Object> input) {
        TargetSpec target = parseAndValidateTarget(userId, input);
        boolean confirmReindex = Boolean.TRUE.equals(input.get("confirmReindex"));

        ProbeOutcome probe = executeProbe(userId, target);

        ResolvedEmbeddingConfig current = resolveActiveEmbeddingConfig(userId);
        Map<String, Object> currentStats = repository.getSourceIndexStats(userId, current.model(), current.dimension());
        int totalSources = ((Number) currentStats.getOrDefault("totalSources", 0)).intValue();
        boolean configChanged = !target.mode().equals(current.mode())
                || !target.model().equals(current.model())
                || ("custom".equals(target.mode()) && !target.providerId().equals(current.providerId()))
                || probe.dimension() != current.dimension()
                || current.providerInvalid();

        if (configChanged && totalSources > 0 && !confirmReindex) {
            Map<String, Object> confirmResp = new LinkedHashMap<>();
            confirmResp.put("saved", false);
            confirmResp.put("needsConfirmation", true);
            confirmResp.put("mode", target.mode());
            confirmResp.put("providerId", target.providerId());
            confirmResp.put("providerName", target.providerName());
            confirmResp.put("model", target.model());
            confirmResp.put("detectedDimension", probe.dimension());
            confirmResp.put("requestedDimension", target.requestedDimension());
            confirmResp.put("currentModel", current.model());
            confirmResp.put("currentDimension", current.dimension());
            confirmResp.put("totalSources", totalSources);
            confirmResp.put("isPaidExternal", "custom".equals(target.mode()) && !target.noKeyNeeded());
            confirmResp.put("message", buildConfirmationMessage(target, probe.dimension(), totalSources));
            return confirmResp;
        }

        String nowIso = Instant.now().toString();
        repository.upsertUserMeta(userId, META_EMBEDDING_MODE, target.mode());
        repository.upsertUserMeta(userId, META_EMBEDDING_PROVIDER_ID, target.providerId());
        repository.upsertUserMeta(userId, META_EMBEDDING_MODEL, target.model());
        repository.upsertUserMeta(userId, META_EMBEDDING_DIM, String.valueOf(probe.dimension()));
        repository.upsertUserMeta(
                userId,
                META_EMBEDDING_REQUESTED_DIM,
                target.requestedDimension() == null ? "" : String.valueOf(target.requestedDimension())
        );
        repository.upsertUserMeta(userId, META_EMBEDDING_VERIFIED_AT, nowIso);

        boolean reindexStarted = false;
        if (totalSources > 0 && (configChanged || hasUnsyncedSources(userId, target.model(), probe.dimension()))) {
            if (configChanged) {
                repository.markAllSourcesPending(userId);
            } else {
                repository.markStaleOrFailedSourcesPending(userId, target.model(), probe.dimension(), false);
            }
            List<String> toIndex = repository.listSourceIdsNeedingIndex(userId, target.model(), probe.dimension(), false);
            if (!toIndex.isEmpty()) {
                Map<String, Object> payload = "custom".equals(target.mode())
                        ? target.toInternalPayload(probe.dimension(), properties.guard().allowLocalHttp())
                        : null;
                String traceId = currentTraceId();
                runAfterCommit(() -> reindexWorker.reindexUserSourcesAsync(
                        userId,
                        target.model(),
                        probe.dimension(),
                        target.providerId(),
                        "custom".equals(target.mode()),
                        payload,
                        toIndex,
                        traceId
                ));
                reindexStarted = true;
            }
        }

        Map<String, Object> res = new LinkedHashMap<>();
        res.put("saved", true);
        res.put("needsConfirmation", false);
        res.put("reindexStarted", reindexStarted);
        res.put("detectedDimension", probe.dimension());
        res.put("embedding", getEmbeddingStatus(userId));
        return res;
    }

    @Transactional
    public Map<String, Object> triggerReindex(long userId, boolean onlyFailed) {
        return triggerReindex(userId, onlyFailed, false);
    }

    @Transactional
    public Map<String, Object> triggerReindex(long userId, boolean onlyFailed, boolean forceAll) {
        ResolvedEmbeddingConfig cfg = resolveActiveEmbeddingConfig(userId);
        if (cfg.providerInvalid()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, cfg.invalidReason());
        }
        if (reindexWorker.isRunning(userId)) {
            Map<String, Object> busyRes = new LinkedHashMap<>();
            busyRes.put("started", false);
            busyRes.put("alreadyRunning", true);
            busyRes.put("embedding", getEmbeddingStatus(userId));
            return busyRes;
        }

        if (forceAll && !onlyFailed) {
            repository.markAllSourcesPending(userId);
        }
        List<String> ids = repository.listSourceIdsNeedingIndex(userId, cfg.model(), cfg.dimension(), onlyFailed);
        boolean started = false;
        if (!ids.isEmpty()) {
            if (!forceAll) {
                repository.markStaleOrFailedSourcesPending(userId, cfg.model(), cfg.dimension(), onlyFailed);
            }
            String traceId = currentTraceId();
            Map<String, Object> payload = "custom".equals(cfg.mode()) ? cfg.toInternalPayload() : null;
            runAfterCommit(() -> reindexWorker.reindexUserSourcesAsync(
                    userId,
                    cfg.model(),
                    cfg.dimension(),
                    cfg.providerId(),
                    "custom".equals(cfg.mode()),
                    payload,
                    ids,
                    traceId
            ));
            started = true;
        }

        Map<String, Object> res = new LinkedHashMap<>();
        res.put("started", started);
        res.put("queuedCount", ids.size());
        res.put("embedding", getEmbeddingStatus(userId));
        return res;
    }

    public void recordSingleSourceIndexUsage(
            long userId,
            ResolvedEmbeddingConfig cfg,
            Map<String, Object> indexResult,
            String traceId,
            boolean success,
            String errorMsg,
            int fallbackLatencyMs
    ) {
        if (cfg == null || !"custom".equals(cfg.mode())) {
            return;
        }
        try {
            int promptTokens = indexResult != null && indexResult.get("promptTokens") instanceof Number n
                    ? Math.max(0, n.intValue()) : 0;
            int totalTokens = indexResult != null && indexResult.get("totalTokens") instanceof Number n
                    ? Math.max(0, n.intValue()) : promptTokens;
            if (success && totalTokens <= 0) {
                return;
            }
            BigDecimal estCny = BigDecimal.ZERO;
            if (indexResult != null && indexResult.get("estimatedCny") instanceof Number n) {
                estCny = BigDecimal.valueOf(Math.max(0.0, n.doubleValue())).setScale(4, RoundingMode.HALF_UP);
            }
            int latencyMs = indexResult != null && indexResult.get("embedLatencyMs") instanceof Number n && n.intValue() > 0
                    ? n.intValue()
                    : fallbackLatencyMs;
            repository.insertUsageLog(
                    userId,
                    "emb_idx_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16),
                    budgetService.currentDbDayKey(),
                    cfg.providerId(),
                    cfg.model(),
                    success ? "success" : "failed",
                    promptTokens,
                    0,
                    totalTokens,
                    estCny,
                    errorMsg,
                    "embedding_index",
                    traceId,
                    null,
                    latencyMs
            );
        } catch (Exception ex) {
            log.debug("Failed to record single-source embedding usage: {}", ex.getMessage());
        }
    }

    private boolean hasUnsyncedSources(long userId, String targetModel, int targetDim) {
        Map<String, Object> stats = repository.getSourceIndexStats(userId, targetModel, targetDim);
        int pending = ((Number) stats.getOrDefault("pendingSources", 0)).intValue();
        int failed = ((Number) stats.getOrDefault("failedSources", 0)).intValue();
        int stale = ((Number) stats.getOrDefault("staleSources", 0)).intValue();
        return pending > 0 || failed > 0 || stale > 0;
    }

    private TargetSpec parseAndValidateTarget(long userId, Map<String, Object> input) {
        if (input == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "向量化配置参数无效。");
        }
        String rawMode = input.get("mode") instanceof String s ? s.trim().toLowerCase() : "builtin";
        if ("builtin".equals(rawMode)) {
            return new TargetSpec(
                    "builtin",
                    "builtin",
                    "内置免费模型",
                    "",
                    PresetProviders.BUILTIN_EMBEDDING_MODEL,
                    "",
                    null,
                    true
            );
        }
        if (!"custom".equals(rawMode)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "向量化模式仅支持 builtin 或 custom。");
        }

        String providerId = input.get("providerId") instanceof String s ? s.trim() : "";
        String model = input.get("model") instanceof String s ? s.trim() : "";
        Integer requestedDimension = parseOptionalRequestedDimension(input.get("requestedDimension"));
        if (providerId.isEmpty() || providerId.length() > 128) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请选择用于文本向量化的供应商渠道。");
        }
        if (model.isEmpty() || model.length() > 120 || model.indexOf('\0') >= 0
                || model.indexOf('\r') >= 0 || model.indexOf('\n') >= 0) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "文本嵌入模型名称须为 1 到 120 个字符的有效标识。");
        }

        ConnectionService.ResolvedProviderCredential cred = connectionService.resolveProviderCredential(userId, providerId);
        if (cred == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "所选渠道尚未配置有效 API 密钥，请先在「模型与连接」保存并验证该渠道。");
        }
        return new TargetSpec(
                "custom",
                cred.providerId(),
                cred.providerName(),
                cred.baseUrl(),
                model,
                cred.apiKey() == null ? "" : cred.apiKey(),
                requestedDimension,
                cred.noKeyNeeded()
        );
    }

    private static Integer parseOptionalRequestedDimension(Object raw) {
        if (raw == null) {
            return null;
        }
        if (raw instanceof String s) {
            String trimmed = s.trim();
            if (trimmed.isEmpty()) return null;
            try {
                int v = Integer.parseInt(trimmed);
                if (v < 64 || v > 4096) {
                    throw new ApiException(HttpStatus.BAD_REQUEST, "自定义向量维度须为 64 到 4096 之间的整数。");
                }
                return v;
            } catch (NumberFormatException ex) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "自定义向量维度须为 64 到 4096 之间的整数。");
            }
        }
        if (raw instanceof Number n) {
            double d = n.doubleValue();
            if (!Double.isFinite(d) || Math.floor(d) != d || d < 64 || d > 4096) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "自定义向量维度须为 64 到 4096 之间的整数。");
            }
            return n.intValue();
        }
        throw new ApiException(HttpStatus.BAD_REQUEST, "自定义向量维度须为 64 到 4096 之间的整数。");
    }

    private ProbeOutcome executeProbe(long userId, TargetSpec target) {
        if ("builtin".equals(target.mode())) {
            return new ProbeOutcome(PresetProviders.BUILTIN_EMBEDDING_DIM, 0, 0, 0.0);
        }
        String traceId = currentTraceId();
        long startedNs = System.nanoTime();
        try {
            Map<String, Object> res = pythonRagClient.probeEmbedding(
                    target.toInternalPayload(null, properties.guard().allowLocalHttp()),
                    traceId
            );
            int dim = res != null && res.get("dimension") instanceof Number n ? n.intValue() : 0;
            if (dim <= 0) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "嵌入模型探活未返回有效的向量维度，未保存配置。");
            }
            int totalTokens = res.get("totalTokens") instanceof Number n ? Math.max(0, n.intValue()) : 0;
            int promptTokens = res.get("promptTokens") instanceof Number n ? Math.max(0, n.intValue()) : totalTokens;
            double estCny = res.get("estimatedCny") instanceof Number n ? Math.max(0.0, n.doubleValue()) : 0.0;
            int latencyMs = res.get("latencyMs") instanceof Number n && n.intValue() > 0
                    ? n.intValue()
                    : (int) Math.max(1L, (System.nanoTime() - startedNs) / 1_000_000L);

            repository.insertUsageLog(
                    userId,
                    "emb_probe_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16),
                    budgetService.currentDbDayKey(),
                    target.providerId(),
                    target.model(),
                    "success",
                    promptTokens,
                    0,
                    totalTokens,
                    BigDecimal.valueOf(estCny).setScale(4, RoundingMode.HALF_UP),
                    null,
                    "embedding_probe",
                    traceId,
                    null,
                    latencyMs
            );
            return new ProbeOutcome(dim, latencyMs, totalTokens, estCny);
        } catch (ApiException ex) {
            int latencyMs = (int) Math.max(1L, (System.nanoTime() - startedNs) / 1_000_000L);
            try {
                repository.insertUsageLog(
                        userId,
                        "emb_probe_" + UUID.randomUUID().toString().replace("-", "").substring(0, 16),
                        budgetService.currentDbDayKey(),
                        target.providerId(),
                        target.model(),
                        "failed",
                        0,
                        0,
                        0,
                        BigDecimal.ZERO,
                        ex.getMessage(),
                        "embedding_probe",
                        traceId,
                        null,
                        latencyMs
                );
            } catch (Exception ignored) {
                // ignore logging error
            }
            throw ex;
        }
    }

    private static String buildConfirmationMessage(TargetSpec target, int dim, int totalSources) {
        if ("builtin".equals(target.mode())) {
            return String.format(
                    "已确认切换到内置免费模型 %s（%d 维）。当前知识库有 %d 篇资料，切换后将在后台免费重建向量索引（重建期间仍可正常检索与起草）。",
                    target.model(), dim, totalSources
            );
        }
        String costHint = target.noKeyNeeded()
                ? "本地接口通常不产生外部调用费用"
                : "会按资料字数产生少量外部嵌入 API 费用（不占用聊天每日防刷上限，会记入用量账本）";
        return String.format(
                "已探活 %s · %s（自动探测为 %d 维）。切换后将在后台为当前 %d 篇知识库资料重建向量索引，%s；重建完成前旧资料自动走关键词检索兜底。是否继续切换？",
                target.providerName(), target.model(), dim, totalSources, costHint
        );
    }

    private static void runAfterCommit(Runnable action) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    action.run();
                }
            });
        } else {
            action.run();
        }
    }

    private static String currentTraceId() {
        String traceId = MDC.get(TraceIdFilter.TRACE_ID_MDC_KEY);
        return (traceId == null || traceId.isBlank()) ? UUID.randomUUID().toString().replace("-", "") : traceId;
    }

    private static int parsePositiveInt(String raw, int fallback) {
        if (raw == null || raw.isBlank()) return fallback;
        try {
            int val = Integer.parseInt(raw.trim());
            return val > 0 ? val : fallback;
        } catch (NumberFormatException ex) {
            return fallback;
        }
    }

    private record TargetSpec(
            String mode,
            String providerId,
            String providerName,
            String baseUrl,
            String model,
            String apiKey,
            Integer requestedDimension,
            boolean noKeyNeeded
    ) {
        Map<String, Object> toInternalPayload(Integer dimension, boolean allowLocalHttp) {
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("mode", mode);
            map.put("providerId", providerId);
            map.put("providerName", providerName);
            map.put("baseUrl", baseUrl);
            map.put("apiKey", apiKey);
            map.put("model", model);
            if (dimension != null && dimension > 0) {
                map.put("dimension", dimension);
            }
            if (requestedDimension != null && requestedDimension > 0) {
                map.put("requestedDimension", requestedDimension);
            }
            map.put("allowLocalHttp", allowLocalHttp);
            map.put("noKeyNeeded", noKeyNeeded);
            return map;
        }
    }

    private record ProbeOutcome(int dimension, int latencyMs, int totalTokens, double estimatedCny) {
    }

    public record ResolvedEmbeddingConfig(
            String mode,
            String providerId,
            String providerName,
            String baseUrl,
            String model,
            String apiKey,
            int dimension,
            Integer requestedDimension,
            boolean allowLocalHttp,
            boolean noKeyNeeded,
            boolean providerInvalid,
            String invalidReason,
            String verifiedAt
    ) {
        public Map<String, Object> toInternalPayload() {
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("mode", mode);
            map.put("providerId", providerId);
            map.put("providerName", providerName);
            map.put("baseUrl", baseUrl);
            map.put("apiKey", apiKey);
            map.put("model", model);
            if (dimension > 0) {
                map.put("dimension", dimension);
            }
            if (requestedDimension != null && requestedDimension > 0) {
                map.put("requestedDimension", requestedDimension);
            }
            map.put("allowLocalHttp", allowLocalHttp);
            map.put("noKeyNeeded", noKeyNeeded);
            return map;
        }
    }
}
