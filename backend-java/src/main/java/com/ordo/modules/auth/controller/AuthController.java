package com.ordo.modules.auth.controller;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.modules.auth.service.AuthService;
import com.ordo.security.AuthPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final AuthService authService;
    private final OrdoProperties properties;

    public AuthController(AuthService authService, OrdoProperties properties) {
        this.authService = authService;
        this.properties = properties;
    }

    @GetMapping("/dev-inbox")
    public Map<String, Object> devInbox(@RequestParam(name = "email", required = false) String email) {
        if (!properties.auth().devEndpointsEnabled()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "未开启开发测试邮箱查看功能。");
        }
        return Map.of("messages", authService.listDevInbox(email));
    }

    @GetMapping("/dev-captcha")
    public Map<String, Object> devCaptcha(@RequestParam(name = "id", required = false) String id) {
        if (!properties.auth().devEndpointsEnabled()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "未开启开发测试辅助接口。");
        }
        Map<String, Object> target = authService.peekCaptchaTarget(id);
        if (target == null) {
            throw new ApiException(HttpStatus.NOT_FOUND, "未找到拼图题目。");
        }
        return target;
    }

    @GetMapping("/captcha")
    public Map<String, Object> captcha(HttpServletRequest req) {
        return authService.createCaptchaChallenge(req);
    }

    @PostMapping("/captcha/verify")
    public Map<String, Object> verifyCaptcha(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        if (body == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "人机验证参数无效。");
        }
        String challengeId = asString(body.get("challengeId"));
        Double offsetX = asDouble(body.get("offsetX"));
        Double durationMs = asDouble(body.get("durationMs"));
        List<List<Double>> trail = asTrail(body.get("trail"));
        return authService.verifyCaptchaChallenge(req, challengeId, offsetX, durationMs, trail);
    }

    @GetMapping("/me")
    public Map<String, Object> me(@AuthenticationPrincipal AuthPrincipal principal) {
        if (principal == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录后再访问工作台。");
        }
        Map<String, Object> user = new LinkedHashMap<>();
        user.put("id", principal.userId());
        user.put("email", principal.email());
        user.put("displayName", principal.displayName());
        user.put("role", principal.role());

        Map<String, Object> resp = new LinkedHashMap<>();
        resp.put("authMode", "multi_tenant");
        resp.put("user", user);
        return resp;
    }

    @PostMapping("/send-code")
    public Map<String, Object> sendCode(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        assertAllowedKeys(body, Set.of("email", "purpose", "captchaToken"), "发送验证码请求参数无效。");
        return authService.sendCode(
                req,
                asString(body.get("email")),
                asString(body.get("purpose")),
                asString(body.get("captchaToken"))
        );
    }

    @PostMapping("/register")
    public ResponseEntity<Map<String, Object>> register(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        assertAllowedKeys(body, Set.of("email", "code", "password", "displayName"), "注册请求参数无效。");
        AuthService.SessionResult res = authService.register(
                req,
                asString(body.get("email")),
                asString(body.get("code")),
                asString(body.get("password")),
                asString(body.get("displayName"))
        );
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("accessToken", res.accessToken());
        payload.put("expiresIn", res.expiresIn());
        payload.put("user", res.user());
        payload.put("claimedLegacy", false);
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, res.cookieHeader())
                .body(payload);
    }

    @PostMapping("/login")
    public ResponseEntity<Map<String, Object>> login(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        assertAllowedKeys(body, Set.of("email", "password"), "登录请求参数无效。");
        AuthService.SessionResult res = authService.login(
                req,
                asString(body.get("email")),
                asString(body.get("password"))
        );
        return buildSessionResponse(res);
    }

    @PostMapping("/login-code")
    public ResponseEntity<Map<String, Object>> loginCode(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        assertAllowedKeys(body, Set.of("email", "code"), "验证码登录请求参数无效。");
        AuthService.SessionResult res = authService.loginWithCode(
                req,
                asString(body.get("email")),
                asString(body.get("code"))
        );
        return buildSessionResponse(res);
    }

    @PostMapping("/refresh")
    public ResponseEntity<Map<String, Object>> refresh(HttpServletRequest req) {
        AuthService.SessionResult res = authService.refresh(req);
        return buildSessionResponse(res);
    }

    @PostMapping("/logout")
    public ResponseEntity<Map<String, Object>> logout(
            HttpServletRequest req,
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (body != null) {
            assertAllowedKeys(body, Set.of("allDevices"), "退出登录参数无效。");
        }
        boolean allDevices = body != null && Boolean.TRUE.equals(body.get("allDevices"));
        String clearCookie = authService.logout(req, principal, allDevices);
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, clearCookie)
                .body(Map.of("ok", true));
    }

    @PostMapping("/reset-password")
    public ResponseEntity<Map<String, Object>> resetPassword(HttpServletRequest req, @RequestBody(required = false) Map<String, Object> body) {
        assertAllowedKeys(body, Set.of("email", "code", "newPassword"), "重置密码请求参数无效。");
        String clearCookie = authService.resetPassword(
                req,
                asString(body.get("email")),
                asString(body.get("code")),
                asString(body.get("newPassword"))
        );
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, clearCookie)
                .body(Map.of("ok", true, "message", "密码已重置，所有旧设备登录状态已失效，请使用新密码登录。"));
    }

    @PostMapping("/change-password")
    public ResponseEntity<Map<String, Object>> changePassword(
            HttpServletRequest req,
            @AuthenticationPrincipal AuthPrincipal principal,
            @RequestBody(required = false) Map<String, Object> body
    ) {
        if (principal == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录后再修改密码。");
        }
        assertAllowedKeys(body, Set.of("currentPassword", "newPassword"), "修改密码请求参数无效。");
        AuthService.SessionResult res = authService.changePassword(
                req,
                principal,
                asString(body.get("currentPassword")),
                asString(body.get("newPassword"))
        );
        return buildSessionResponse(res);
    }

    private static ResponseEntity<Map<String, Object>> buildSessionResponse(AuthService.SessionResult res) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("accessToken", res.accessToken());
        payload.put("expiresIn", res.expiresIn());
        payload.put("user", res.user());
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, res.cookieHeader())
                .body(payload);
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

    private static String asString(Object val) {
        return val instanceof String s ? s : null;
    }

    private static Double asDouble(Object val) {
        if (val instanceof Number n) {
            return n.doubleValue();
        }
        return null;
    }

    private static List<List<Double>> asTrail(Object raw) {
        if (!(raw instanceof List<?> outer)) {
            return null;
        }
        List<List<Double>> result = new ArrayList<>(outer.size());
        for (Object item : outer) {
            if (!(item instanceof List<?> inner)) {
                return null;
            }
            List<Double> pt = new ArrayList<>(inner.size());
            for (Object coord : inner) {
                if (coord instanceof Number n) {
                    pt.add(n.doubleValue());
                } else {
                    return null;
                }
            }
            result.add(pt);
        }
        return result;
    }
}
