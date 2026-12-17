package com.ordo.security;

public record AuthPrincipal(
        Long userId,
        String email,
        String displayName,
        String role,
        String jti,
        long expEpochSeconds
) {
}
