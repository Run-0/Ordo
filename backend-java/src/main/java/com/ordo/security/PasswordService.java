package com.ordo.security;

import com.ordo.common.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;

import java.util.Locale;
import java.util.regex.Pattern;

@Component
public class PasswordService {

    private static final Pattern EMAIL_PATTERN = Pattern.compile(
            "^[^\\s@<>()\\[\\],;:\\\\\"]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$",
            Pattern.CASE_INSENSITIVE
    );

    private final PasswordEncoder encoder = new BCryptPasswordEncoder(10);
    private final String dummyHash;

    public PasswordService() {
        this.dummyHash = encoder.encode("ordo-dummy-password-for-timing-defense");
    }

    public String normalizeEmail(String rawEmail) {
        if (rawEmail == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请输入有效的邮箱地址。");
        }
        String normalized = rawEmail.trim().toLowerCase(Locale.ROOT);
        if (normalized.isEmpty() || normalized.length() > 254 || normalized.indexOf('\0') >= 0
                || !EMAIL_PATTERN.matcher(normalized).matches()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "邮箱格式无效，请检查后重试。");
        }
        return normalized;
    }

    public String validatePasswordStrength(String rawPassword, String label) {
        String fieldLabel = (label == null || label.isBlank()) ? "密码" : label;
        if (rawPassword == null || rawPassword.indexOf('\0') >= 0) {
            throw new ApiException(HttpStatus.BAD_REQUEST, fieldLabel + "格式无效。");
        }
        if (rawPassword.trim().isEmpty() || rawPassword.length() < 8) {
            throw new ApiException(HttpStatus.BAD_REQUEST, fieldLabel + "长度至少需要 8 个字符。");
        }
        if (rawPassword.length() > 128) {
            throw new ApiException(HttpStatus.BAD_REQUEST, fieldLabel + "最多不能超过 128 个字符。");
        }
        return rawPassword;
    }

    public String hashPassword(String rawPassword) {
        validatePasswordStrength(rawPassword, "密码");
        return encoder.encode(rawPassword);
    }

    public boolean verifyPassword(String rawPassword, String storedHash) {
        if (rawPassword == null || rawPassword.isEmpty() || rawPassword.indexOf('\0') >= 0) {
            return false;
        }
        String target = (storedHash == null || storedHash.isBlank()) ? dummyHash : storedHash;
        try {
            return encoder.matches(rawPassword, target);
        } catch (IllegalArgumentException ex) {
            return false;
        }
    }

    public void performDummyCheck(String rawPassword) {
        encoder.matches(rawPassword == null ? "" : rawPassword, dummyHash);
    }
}
