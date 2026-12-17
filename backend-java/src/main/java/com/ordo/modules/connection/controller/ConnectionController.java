package com.ordo.modules.connection.controller;

import com.ordo.common.ApiException;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.security.AuthPrincipal;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.math.BigDecimal;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api/connection")
public class ConnectionController {

    private static final Set<String> PROVIDER_ALLOWED_KEYS = Set.of(
            "id", "name", "baseUrl", "apiKey", "custom", "noKeyNeeded",
            "syncModels", "activate", "selectedModels", "models"
    );
    private static final Set<String> LOG_STATUSES = Set.of("all", "success", "failed", "pending");

    private final ConnectionService connectionService;

    public ConnectionController(ConnectionService connectionService) {
        this.connectionService = connectionService;
    }

    @GetMapping("/status")
    public Map<String, Object> status(@AuthenticationPrincipal AuthPrincipal principal) {
        return connectionService.getStatus(requireUserId(principal));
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
        return connectionService.clearProviderOrDelete(requireUserId(principal), id.trim(), action);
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
