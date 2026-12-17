package com.ordo.modules.auth.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.guard.RedisRateLimiter;
import com.ordo.modules.auth.entity.RefreshTokenEntity;
import com.ordo.modules.auth.entity.UserEntity;
import com.ordo.modules.auth.mapper.RefreshTokenMapper;
import com.ordo.modules.auth.mapper.UserMapper;
import com.ordo.security.AuthPrincipal;
import com.ordo.security.JwtTokenService;
import com.ordo.security.MailOtpService;
import com.ordo.security.PasswordService;
import com.ordo.security.SliderCaptchaService;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Base64;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class AuthService {

    public static final String REFRESH_COOKIE_NAME = "sw_refresh";
    private static final Set<String> VALID_PURPOSES = Set.of("register", "login", "reset_password");

    private final UserMapper userMapper;
    private final RefreshTokenMapper refreshTokenMapper;
    private final JdbcTemplate jdbcTemplate;
    private final PasswordService passwordService;
    private final JwtTokenService jwtTokenService;
    private final SliderCaptchaService captchaService;
    private final MailOtpService mailOtpService;
    private final RedisRateLimiter rateLimiter;
    private final OrdoProperties properties;
    private final SecureRandom secureRandom = new SecureRandom();

    public AuthService(
            UserMapper userMapper,
            RefreshTokenMapper refreshTokenMapper,
            JdbcTemplate jdbcTemplate,
            PasswordService passwordService,
            JwtTokenService jwtTokenService,
            SliderCaptchaService captchaService,
            MailOtpService mailOtpService,
            RedisRateLimiter rateLimiter,
            OrdoProperties properties
    ) {
        this.userMapper = userMapper;
        this.refreshTokenMapper = refreshTokenMapper;
        this.jdbcTemplate = jdbcTemplate;
        this.passwordService = passwordService;
        this.jwtTokenService = jwtTokenService;
        this.captchaService = captchaService;
        this.mailOtpService = mailOtpService;
        this.rateLimiter = rateLimiter;
        this.properties = properties;
    }

    public Map<String, Object> createCaptchaChallenge(HttpServletRequest req) {
        return captchaService.createChallenge(getClientIp(req));
    }

    public Map<String, Object> verifyCaptchaChallenge(
            HttpServletRequest req,
            String challengeId,
            Double offsetX,
            Double durationMs,
            List<List<Double>> trail
    ) {
        return captchaService.verifyChallenge(getClientIp(req), challengeId, offsetX, durationMs, trail);
    }

    public Map<String, Object> peekCaptchaTarget(String challengeId) {
        return captchaService.peekChallengeTarget(challengeId);
    }

    public List<Map<String, Object>> listDevInbox(String emailFilter) {
        return mailOtpService.listDevInbox(emailFilter);
    }

    public Map<String, Object> sendCode(HttpServletRequest req, String rawEmail, String purpose, String captchaToken) {
        String email = passwordService.normalizeEmail(rawEmail);
        if (purpose == null || !VALID_PURPOSES.contains(purpose)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "验证码用途须为 register、login 或 reset_password。");
        }

        String ip = getClientIp(req);
        captchaService.consumeToken(ip, captchaToken);
        rateLimiter.consumeWindow("otp-ip-hourly", ip, 12, 3_600_000L, "当前网络发送验证码次数已达上限");
        mailOtpService.checkAndSetCooldown(purpose, email);

        UserEntity existing = findUserByEmail(email);
        if ("register".equals(purpose)) {
            if (existing != null) {
                throw new ApiException(HttpStatus.CONFLICT, "该邮箱已注册，请直接登录或使用找回密码。");
            }
        } else if ("login".equals(purpose)) {
            if (existing == null || !"active".equals(existing.getStatus())) {
                throw new ApiException(HttpStatus.NOT_FOUND, "该邮箱尚未注册，请先切换到「邮箱注册」完成账号注册。");
            }
        } else if ("reset_password".equals(purpose)) {
            if (existing == null || !"active".equals(existing.getStatus())) {
                return Map.of("ok", true, "message", "如果该邮箱已在本站注册，验证码已发往你的邮箱（10 分钟内有效）。");
            }
        }

        try {
            mailOtpService.issueAndSendCode(email, purpose);
        } catch (RuntimeException ex) {
            mailOtpService.releaseCooldown(purpose, email);
            throw ex;
        }
        return Map.of("ok", true, "message", "验证码已发送，请查收邮箱（10 分钟内有效）。");
    }

    @Transactional
    public SessionResult register(HttpServletRequest req, String rawEmail, String code, String rawPassword, String rawDisplayName) {
        String email = passwordService.normalizeEmail(rawEmail);
        String password = passwordService.validatePasswordStrength(rawPassword, "密码");
        String displayName = rawDisplayName == null ? "" : rawDisplayName.trim();
        if (displayName.indexOf('\0') >= 0 || displayName.length() > 40) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "昵称最多 40 个字符。");
        }
        if (displayName.isEmpty()) {
            String localPart = email.split("@", 2)[0];
            displayName = localPart.substring(0, Math.min(40, localPart.length()));
        }

        rateLimiter.consumeWindow("otp-verify-ip", getClientIp(req), 25, 60_000L, "当前操作过于频繁");
        mailOtpService.verifyAndConsume(email, "register", code);

        if (findUserByEmail(email) != null) {
            throw new ApiException(HttpStatus.CONFLICT, "该邮箱已注册，请直接登录或使用找回密码。");
        }

        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        String adminEmail = properties.auth().adminEmail() == null ? "" : properties.auth().adminEmail().trim().toLowerCase(Locale.ROOT);
        String role = (!adminEmail.isEmpty() && adminEmail.equals(email)) ? "admin" : "user";

        UserEntity user = new UserEntity();
        user.setEmail(email);
        user.setDisplayName(displayName);
        user.setPasswordHash(passwordService.hashPassword(password));
        user.setRole(role);
        user.setStatus("active");
        user.setTokenVersion(1);
        user.setEmailVerifiedAt(now);
        user.setCreatedAt(now);
        user.setUpdatedAt(now);
        user.setLastLoginAt(now);

        try {
            userMapper.insert(user);
        } catch (DuplicateKeyException ex) {
            throw new ApiException(HttpStatus.CONFLICT, "该邮箱已注册，请直接登录或使用找回密码。");
        }

        jdbcTemplate.update(
                """
                INSERT INTO ai_guard_settings (user_id, daily_limit_cny, last_daily_limit_cny, timezone, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (user_id) DO NOTHING
                """,
                user.getId(),
                properties.guard().defaultDailyLimitCny(),
                properties.guard().defaultDailyLimitCny(),
                properties.guard().timezone(),
                now
        );

        return issueSession(user, req);
    }

    @Transactional
    public SessionResult login(HttpServletRequest req, String rawEmail, String password) {
        String email = passwordService.normalizeEmail(rawEmail);
        if (password == null || password.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请输入密码。");
        }

        rateLimiter.consumeWindow("login-ip", getClientIp(req), 25, 60_000L, "登录尝试过于频繁");
        rateLimiter.assertNotLocked("login-fail-email", email, "连续输错密码次数过多，请稍后再试");

        UserEntity user = findUserByEmail(email);
        boolean valid;
        if (user == null || !"active".equals(user.getStatus()) || user.getPasswordHash() == null || user.getPasswordHash().isBlank()) {
            passwordService.performDummyCheck(password);
            valid = false;
        } else {
            valid = passwordService.verifyPassword(password, user.getPasswordHash());
        }

        if (!valid) {
            rateLimiter.recordFailure("login-fail-email", email, 5, 15 * 60_000L, 15 * 60_000L);
            throw new ApiException(HttpStatus.UNAUTHORIZED, "邮箱或密码错误。");
        }

        rateLimiter.clearFailures("login-fail-email", email);
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        userMapper.update(null, new LambdaUpdateWrapper<UserEntity>()
                .eq(UserEntity::getId, user.getId())
                .set(UserEntity::getLastLoginAt, now)
                .set(UserEntity::getUpdatedAt, now));
        return issueSession(user, req);
    }

    @Transactional
    public SessionResult loginWithCode(HttpServletRequest req, String rawEmail, String code) {
        String email = passwordService.normalizeEmail(rawEmail);
        rateLimiter.consumeWindow("otp-verify-ip", getClientIp(req), 25, 60_000L, "当前操作过于频繁");
        rateLimiter.assertNotLocked("login-fail-email", email, "连续登录失败次数过多，请稍后再试");

        mailOtpService.verifyAndConsume(email, "login", code);

        UserEntity user = findUserByEmail(email);
        if (user == null || !"active".equals(user.getStatus())) {
            throw new ApiException(HttpStatus.NOT_FOUND, "该邮箱尚未注册，请先切换到「邮箱注册」完成账号注册。");
        }

        rateLimiter.clearFailures("login-fail-email", email);
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        userMapper.update(null, new LambdaUpdateWrapper<UserEntity>()
                .eq(UserEntity::getId, user.getId())
                .set(UserEntity::getLastLoginAt, now)
                .set(UserEntity::getUpdatedAt, now));
        return issueSession(user, req);
    }

    @Transactional(noRollbackFor = ApiException.class)
    public SessionResult refresh(HttpServletRequest req) {
        String rawCookie = extractRefreshCookie(req);
        if (rawCookie == null || rawCookie.isBlank()) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "未检测到有效登录凭证，请重新登录。");
        }

        String tokenHash = sha256Hex(rawCookie);
        RefreshTokenEntity existing = refreshTokenMapper.selectOne(
                new LambdaQueryWrapper<RefreshTokenEntity>().eq(RefreshTokenEntity::getTokenHash, tokenHash)
        );
        String clearCookie = buildRefreshCookieHeader("", 0, req);
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);

        if (existing == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "登录状态已过期，请重新登录。", null, null, null, clearCookie);
        }

        if (existing.getRevokedAt() != null) {
            // Refresh Token reuse detected: revoke all sessions for this user and bump token_version
            revokeAllUserSessions(existing.getUserId(), now);
            throw new ApiException(
                    HttpStatus.UNAUTHORIZED,
                    "检测到异常刷新行为，为保护账号安全已强制退出所有设备，请重新登录。",
                    "REFRESH_REUSED",
                    null,
                    null,
                    clearCookie
            );
        }

        if (existing.getExpiresAt() == null || !existing.getExpiresAt().isAfter(now)) {
            refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                    .eq(RefreshTokenEntity::getId, existing.getId())
                    .set(RefreshTokenEntity::getRevokedAt, now));
            throw new ApiException(HttpStatus.UNAUTHORIZED, "登录状态已过期，请重新登录。", null, null, null, clearCookie);
        }

        UserEntity user = userMapper.selectById(existing.getUserId());
        if (user == null || !"active".equals(user.getStatus())) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "登录状态已过期，请重新登录。", null, null, null, clearCookie);
        }

        // Atomically mark old token revoked (only if still unrevoked)
        int updated = refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                .eq(RefreshTokenEntity::getId, existing.getId())
                .isNull(RefreshTokenEntity::getRevokedAt)
                .set(RefreshTokenEntity::getRevokedAt, now));
        if (updated == 0) {
            revokeAllUserSessions(existing.getUserId(), now);
            throw new ApiException(
                    HttpStatus.UNAUTHORIZED,
                    "检测到异常刷新行为，为保护账号安全已强制退出所有设备，请重新登录。",
                    "REFRESH_REUSED",
                    null,
                    null,
                    clearCookie
            );
        }

        return issueSession(user, req);
    }

    @Transactional
    public String logout(HttpServletRequest req, AuthPrincipal principal, boolean allDevices) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        if (principal != null) {
            jwtTokenService.blacklistToken(principal.jti(), principal.expEpochSeconds());
        }
        if (allDevices) {
            if (principal == null) {
                throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录后再执行全设备退出。");
            }
            revokeAllUserSessions(principal.userId(), now);
        } else {
            String rawCookie = extractRefreshCookie(req);
            if (rawCookie != null && !rawCookie.isBlank()) {
                refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                        .eq(RefreshTokenEntity::getTokenHash, sha256Hex(rawCookie))
                        .isNull(RefreshTokenEntity::getRevokedAt)
                        .set(RefreshTokenEntity::getRevokedAt, now));
            }
        }
        return buildRefreshCookieHeader("", 0, req);
    }

    @Transactional
    public String resetPassword(HttpServletRequest req, String rawEmail, String code, String rawNewPassword) {
        String email = passwordService.normalizeEmail(rawEmail);
        String newPassword = passwordService.validatePasswordStrength(rawNewPassword, "新密码");
        rateLimiter.consumeWindow("otp-verify-ip", getClientIp(req), 25, 60_000L, "当前操作过于频繁");

        mailOtpService.verifyAndConsume(email, "reset_password", code);

        UserEntity user = findUserByEmail(email);
        if (user == null || !"active".equals(user.getStatus())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "验证码不正确或账号不可用。");
        }

        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        int nextVersion = (user.getTokenVersion() == null ? 1 : user.getTokenVersion()) + 1;
        userMapper.update(null, new LambdaUpdateWrapper<UserEntity>()
                .eq(UserEntity::getId, user.getId())
                .set(UserEntity::getPasswordHash, passwordService.hashPassword(newPassword))
                .set(UserEntity::getTokenVersion, nextVersion)
                .set(UserEntity::getUpdatedAt, now));
        refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                .eq(RefreshTokenEntity::getUserId, user.getId())
                .isNull(RefreshTokenEntity::getRevokedAt)
                .set(RefreshTokenEntity::getRevokedAt, now));
        rateLimiter.clearFailures("login-fail-email", email);

        return buildRefreshCookieHeader("", 0, req);
    }

    @Transactional
    public SessionResult changePassword(HttpServletRequest req, AuthPrincipal principal, String currentPassword, String rawNewPassword) {
        if (currentPassword == null || currentPassword.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请填写当前密码。");
        }
        String newPassword = passwordService.validatePasswordStrength(rawNewPassword, "新密码");
        if (currentPassword.equals(newPassword)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "新密码不能与当前密码相同。");
        }

        String failKey = String.valueOf(principal.userId());
        rateLimiter.assertNotLocked("change-pw", failKey, "连续验证原密码失败次数过多，请稍后再试");

        UserEntity user = userMapper.selectById(principal.userId());
        if (user == null || !"active".equals(user.getStatus())
                || !passwordService.verifyPassword(currentPassword, user.getPasswordHash())) {
            rateLimiter.recordFailure("change-pw", failKey, 5, 15 * 60_000L, 15 * 60_000L);
            throw new ApiException(HttpStatus.UNAUTHORIZED, "当前密码不正确。");
        }

        rateLimiter.clearFailures("change-pw", failKey);
        jwtTokenService.blacklistToken(principal.jti(), principal.expEpochSeconds());

        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        int nextVersion = (user.getTokenVersion() == null ? 1 : user.getTokenVersion()) + 1;
        userMapper.update(null, new LambdaUpdateWrapper<UserEntity>()
                .eq(UserEntity::getId, user.getId())
                .set(UserEntity::getPasswordHash, passwordService.hashPassword(newPassword))
                .set(UserEntity::getTokenVersion, nextVersion)
                .set(UserEntity::getUpdatedAt, now));
        refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                .eq(RefreshTokenEntity::getUserId, user.getId())
                .isNull(RefreshTokenEntity::getRevokedAt)
                .set(RefreshTokenEntity::getRevokedAt, now));

        user.setTokenVersion(nextVersion);
        return issueSession(user, req);
    }

    private SessionResult issueSession(UserEntity user, HttpServletRequest req) {
        int tokenVersion = user.getTokenVersion() == null ? 1 : user.getTokenVersion();
        String accessToken = jwtTokenService.issueAccessToken(
                user.getId(), user.getRole(), tokenVersion, user.getEmail(), user.getDisplayName()
        );

        byte[] rawRefreshBytes = new byte[32];
        secureRandom.nextBytes(rawRefreshBytes);
        String refreshToken = Base64.getUrlEncoder().withoutPadding().encodeToString(rawRefreshBytes);

        int refreshTtl = Math.max(300, properties.auth().refreshTtlSeconds());
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        String ua = req.getHeader("User-Agent");
        if (ua != null && ua.length() > 200) {
            ua = ua.substring(0, 200);
        }

        RefreshTokenEntity rt = new RefreshTokenEntity();
        rt.setId(UUID.randomUUID().toString());
        rt.setUserId(user.getId());
        rt.setTokenHash(sha256Hex(refreshToken));
        rt.setUserAgent(ua == null ? "" : ua);
        rt.setExpiresAt(now.plusSeconds(refreshTtl));
        rt.setCreatedAt(now);
        refreshTokenMapper.insert(rt);

        Map<String, Object> publicUser = new LinkedHashMap<>();
        publicUser.put("id", user.getId());
        publicUser.put("email", user.getEmail());
        publicUser.put("displayName", user.getDisplayName());
        publicUser.put("role", user.getRole());

        return new SessionResult(
                accessToken,
                jwtTokenService.getAccessTtlSeconds(),
                publicUser,
                buildRefreshCookieHeader(refreshToken, refreshTtl, req)
        );
    }

    private void revokeAllUserSessions(Long userId, OffsetDateTime now) {
        UserEntity user = userMapper.selectById(userId);
        if (user != null) {
            int nextVersion = (user.getTokenVersion() == null ? 1 : user.getTokenVersion()) + 1;
            userMapper.update(null, new LambdaUpdateWrapper<UserEntity>()
                    .eq(UserEntity::getId, userId)
                    .set(UserEntity::getTokenVersion, nextVersion)
                    .set(UserEntity::getUpdatedAt, now));
        }
        refreshTokenMapper.update(null, new LambdaUpdateWrapper<RefreshTokenEntity>()
                .eq(RefreshTokenEntity::getUserId, userId)
                .isNull(RefreshTokenEntity::getRevokedAt)
                .set(RefreshTokenEntity::getRevokedAt, now));
    }

    private UserEntity findUserByEmail(String email) {
        return userMapper.selectOne(new LambdaQueryWrapper<UserEntity>().eq(UserEntity::getEmail, email));
    }

    private String getClientIp(HttpServletRequest req) {
        if (properties.auth().trustProxy()) {
            String xff = req.getHeader("X-Forwarded-For");
            if (xff != null && !xff.isBlank()) {
                String first = xff.split(",", 2)[0].trim();
                if (!first.isEmpty()) return first;
            }
        }
        String remote = req.getRemoteAddr();
        return (remote == null || remote.isBlank()) ? "127.0.0.1" : remote;
    }

    private String extractRefreshCookie(HttpServletRequest req) {
        Cookie[] cookies = req.getCookies();
        if (cookies != null) {
            for (Cookie c : cookies) {
                if (REFRESH_COOKIE_NAME.equals(c.getName())) {
                    return URLDecoder.decode(c.getValue(), StandardCharsets.UTF_8);
                }
            }
        }
        String rawHeader = req.getHeader("Cookie");
        if (rawHeader == null || rawHeader.isBlank()) {
            return null;
        }
        for (String part : rawHeader.split(";")) {
            int eq = part.indexOf('=');
            if (eq > 0 && REFRESH_COOKIE_NAME.equals(part.substring(0, eq).trim())) {
                return URLDecoder.decode(part.substring(eq + 1).trim(), StandardCharsets.UTF_8);
            }
        }
        return null;
    }

    private String buildRefreshCookieHeader(String value, int maxAgeSeconds, HttpServletRequest req) {
        boolean secure = shouldUseSecureCookie(req);
        String encoded = URLEncoder.encode(value == null ? "" : value, StandardCharsets.UTF_8);
        return REFRESH_COOKIE_NAME + "=" + encoded
                + "; HttpOnly; SameSite=Lax; Path=/api/auth; Max-Age=" + maxAgeSeconds
                + (secure ? "; Secure" : "");
    }

    private boolean shouldUseSecureCookie(HttpServletRequest req) {
        String mode = properties.auth().cookieSecureMode();
        if ("true".equalsIgnoreCase(mode)) return true;
        if ("false".equalsIgnoreCase(mode)) return false;
        if (req.isSecure()) return true;
        if (properties.auth().trustProxy()) {
            String proto = req.getHeader("X-Forwarded-Proto");
            if (proto != null && "https".equalsIgnoreCase(proto.split(",", 2)[0].trim())) {
                return true;
            }
        }
        return false;
    }

    private static String sha256Hex(String value) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (Exception ex) {
            throw new IllegalStateException("SHA-256 failure", ex);
        }
    }

    public record SessionResult(
            String accessToken,
            int expiresIn,
            Map<String, Object> user,
            String cookieHeader
    ) {
    }
}
