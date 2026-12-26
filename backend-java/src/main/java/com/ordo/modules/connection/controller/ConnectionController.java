package com.ordo.modules.connection.controller;

import com.ordo.common.ApiException;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.modules.connection.service.EmbeddingService;
import com.ordo.security.AuthPrincipal;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api/connection")
public class ConnectionController {

    private static final Set<String> PROVIDER_ALLOWED_KEYS = Set.of(
            "id", "name", "baseUrl", "apiKey", "custom", "noKeyNeeded",
            "syncModels", "activate", "selectedModels", "models",
            "thinkingMode", "thinkingDialect", "apiProtocol"
    );
    private static final Set<String> EMBEDDING_PROBE_KEYS = Set.of("mode", "providerId", "model", "requestedDimension");
    private static final Set<String> EMBEDDING_SAVE_KEYS = Set.of("mode", "providerId", "model", "requestedDimension", "confirmReindex");
    private static final Set<String> EMBEDDING_REINDEX_KEYS = Set.of("onlyFailed", "forceAll");
    private static final Set<String> LOG_STATUSES = Set.of("all", "success", "failed", "pending");

    private final ConnectionService connectionService;
    private final EmbeddingService embeddingService;

    public ConnectionController(ConnectionService connectionService) {
        this.connectionService = connectionService;
        this.embeddingService = null;
    }

    @Autowired
    public ConnectionController(ConnectionService connectionService, ObjectProvider<EmbeddingService> embeddingServiceProvider) {
        this.connectionService = connectionService;
        this.embeddingService = embeddingServiceProvider == null ? null : embeddingServiceProvider.getIfAvailable();
    }

    @GetMapping("/status")
    public Map<String, Object> status(@AuthenticationPrincipal AuthPrincipal principal) {
        long userId = requireUserId(principal);
        Map<String, Object> out = new LinkedHashMap<>(connectionService.getStatus(userId));
        if (embeddingService != null) {
            out.put("embedding", embeddingService.getEmbeddingStatus(userId));
        }
        return out;
    }

    @GetMapping("/balance")
    public Map<String, Object> balance(@AuthenticationPrincipal AuthPrincipal principal) {
        return connectionService.probeBalance(requireUserId(principal));
    }

    @GetMapping("/logs")
    public Map<String, Object> logs(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestParam(name = "limit", required = false, defaultValue = "50") String rawLimit,
            @RequestParam(name = "status", required = false, defaultValue = "all") String rawStatus
    ) {
        int limit;
        try {
            limit = Integer.parseInt(rawLimit);
        } catch (NumberFormatException ex) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "运行记录数量须为 1 到 100 的整数。");
        }
        if (limit < 1 || limit > 100) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "运行记录数量须为 1 到 100 的整数。");
        }
        if (!LOG_STATUSES.contains(rawStatus)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "运行记录筛选状态无效。");
        }
        return connectionService.listUsageLogs(requireUserId(principal), limit, rawStatus);
    }

    @PostMapping("/key")
    public Map<String, Object> installKey(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "凭据请求格式错误。");
        }
        return connectionService.installKey(requireUserId(principal), body);
    }

    @PostMapping("/provider")
    public Map<String, Object> saveProvider(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        assertAllowedKeys(body, PROVIDER_ALLOWED_KEYS, "供应商渠道配置参数无效。");
        return connectionService.saveProvider(requireUserId(principal), body);
    }

    @PostMapping("/provider/delete")
    public Map<String, Object> deleteOrClearProvider(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        assertAllowedKeys(body, Set.of("id", "action"), "渠道删除或清密参数无效。");
        if (!(body.get("id") instanceof String id) || id.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "渠道删除或清密参数无效。");
        }
        String action = body.get("action") == null ? "clearKey" : String.valueOf(body.get("action"));
        if (!Set.of("clearKey", "delete", "restore").contains(action)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "渠道删除或清密参数无效。");
        }
        long userId = requireUserId(principal);
        Map<String, Object> out = new LinkedHashMap<>(connectionService.clearProviderOrDelete(userId, id.trim(), action));
        if (embeddingService != null) {
            out.put("embedding", embeddingService.getEmbeddingStatus(userId));
        }
        return out;
    }

    @PostMapping("/provider/sync")
    public Map<String, Object> syncProvider(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        assertAllowedKeys(body, Set.of("providerId"), "同步模型参数无效。");
        String providerId = body.get("providerId") instanceof String s ? s : null;
        return connectionService.syncProviderModels(requireUserId(principal), providerId);
    }

    @PostMapping("/active-model")
    public Map<String, Object> activeModel(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        assertAllowedKeys(body, Set.of("providerId", "model"), "切换模型参数无效。");
        String providerId = body.get("providerId") instanceof String s ? s : null;
        String model = body.get("model") instanceof String s ? s : null;
        return connectionService.setActiveModel(requireUserId(principal), providerId, model);
    }

    @PostMapping("/guard")
    public Map<String, Object> updateGuard(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        assertAllowedKeys(body, Set.of("dailyLimitCny"), "每日用量上限参数无效。");
        Object raw = body.get("dailyLimitCny");
        BigDecimal limit;
        if (raw == null) {
            limit = null;
        } else if (raw instanceof Number n) {
            double d = n.doubleValue();
            if (!Double.isFinite(d) || d < 0 || d > 1000) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "每日防刷上限须为空或 0 到 1000 之间的有效数字。");
            }
            limit = BigDecimal.valueOf(d);
        } else {
            throw new ApiException(HttpStatus.BAD_REQUEST, "每日防刷上限须为空或 0 到 1000 之间的有效数字。");
        }
        return connectionService.updateGuard(requireUserId(principal), limit);
    }

    @PostMapping("/unlock")
    public Map<String, Object> unlock(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body != null && !body.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "解锁参数无效。");
        }
        return connectionService.unlockStaleLock(requireUserId(principal));
    }

    @GetMapping("/embedding/status")
    public Map<String, Object> embeddingStatus(@AuthenticationPrincipal AuthPrincipal principal) {
        requireEmbeddingService();
        return embeddingService.getEmbeddingStatus(requireUserId(principal));
    }

    @PostMapping("/embedding/probe")
    public Map<String, Object> probeEmbedding(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        requireEmbeddingService();
        assertAllowedKeys(body, EMBEDDING_PROBE_KEYS, "文本向量化探活参数无效。");
        return embeddingService.probeEmbedding(requireUserId(principal), body);
    }

    @PostMapping("/embedding")
    public Map<String, Object> saveEmbedding(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        requireEmbeddingService();
        assertAllowedKeys(body, EMBEDDING_SAVE_KEYS, "文本向量化配置参数无效。");
        long userId = requireUserId(principal);
        Map<String, Object> res = embeddingService.saveEmbeddingConfig(userId, body);
        if (Boolean.TRUE.equals(res.get("saved"))) {
            Map<String, Object> merged = new LinkedHashMap<>(connectionService.getStatus(userId));
            merged.putAll(res);
            return merged;
        }
        return res;
    }

    @PostMapping("/embedding/reindex")
    public Map<String, Object> reindexEmbedding(
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        requireEmbeddingService();
        Map<String, Object> safeBody = body == null ? Map.of() : body;
        assertAllowedKeys(safeBody, EMBEDDING_REINDEX_KEYS, "向量重建参数无效。");
        boolean onlyFailed = Boolean.TRUE.equals(safeBody.get("onlyFailed"));
        boolean forceAll = Boolean.TRUE.equals(safeBody.get("forceAll"));
        return embeddingService.triggerReindex(requireUserId(principal), onlyFailed, forceAll);
    }

    private void requireEmbeddingService() {
        if (embeddingService == null) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "文本向量化配置服务未就绪。");
        }
    }

    private static long requireUserId(AuthPrincipal principal) {
        if (principal == null || principal.userId() == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录后再访问工作台。");
        }
        return principal.userId();
    }

    private static void assertAllowedKeys(Map<String, Object> body, Set<String> allowed, String errorMsg) {
        if (body == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, errorMsg);
        }
        for (String key : body.keySet()) {
            if (!allowed.contains(key)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, errorMsg);
            }
        }
    }
}
