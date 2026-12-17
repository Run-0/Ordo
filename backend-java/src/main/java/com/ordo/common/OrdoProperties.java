package com.ordo.common;

import org.springframework.boot.context.properties.ConfigurationProperties;

import java.math.BigDecimal;

@ConfigurationProperties(prefix = "ordo")
public record OrdoProperties(
        String internalToken,
        PythonAgent pythonAgent,
        Auth auth,
        Mail mail,
        Guard guard
) {
    public OrdoProperties {
        if (pythonAgent == null) {
            pythonAgent = new PythonAgent("http://127.0.0.1:8001", 5000);
        }
        if (auth == null) {
            auth = new Auth(
                    "ordo-v2-dev-jwt-secret-key-must-be-at-least-32-bytes-long",
                    "ordo-v2-dev-otp-secret-key-must-be-at-least-32-bytes",
                    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                    900,
                    1209600,
                    "auto",
                    false,
                    "",
                    true
            );
        }
        if (mail == null) {
            mail = new Mail("console", "no-reply@ordo.local");
        }
        if (guard == null) {
            guard = new Guard(new BigDecimal("5.0000"), "Asia/Shanghai");
        }
    }

    public record PythonAgent(
            String baseUrl,
            int timeoutMs
    ) {
    }

    public record Auth(
            String jwtSecret,
            String emailOtpSecret,
            String masterKey,
            int accessTtlSeconds,
            int refreshTtlSeconds,
            String cookieSecureMode,
            boolean trustProxy,
            String adminEmail,
            boolean devEndpointsEnabled
    ) {
    }

    public record Mail(
            String mode,
            String from
    ) {
    }

    public record Guard(
            BigDecimal defaultDailyLimitCny,
            String timezone
    ) {
    }
}
