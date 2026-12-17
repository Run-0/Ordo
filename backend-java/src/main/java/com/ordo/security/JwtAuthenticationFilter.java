package com.ordo.security;

import com.ordo.modules.auth.entity.UserEntity;
import com.ordo.modules.auth.mapper.UserMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.List;
import java.util.Optional;

@Component
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private final JwtTokenService jwtTokenService;
    private final UserMapper userMapper;

    public JwtAuthenticationFilter(JwtTokenService jwtTokenService, UserMapper userMapper) {
        this.jwtTokenService = jwtTokenService;
        this.userMapper = userMapper;
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain
    ) throws ServletException, IOException {
        String header = request.getHeader("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            String rawToken = header.substring(7).trim();
            Optional<JwtTokenService.ParsedAccessToken> parsedOpt = jwtTokenService.parseAccessToken(rawToken);
            if (parsedOpt.isPresent()) {
                JwtTokenService.ParsedAccessToken parsed = parsedOpt.get();
                if (!jwtTokenService.isBlacklisted(parsed.jti())) {
                    UserEntity user = userMapper.selectById(parsed.userId());
                    if (user != null
                            && "active".equals(user.getStatus())
                            && user.getTokenVersion() != null
                            && user.getTokenVersion() == parsed.tokenVersion()) {
                        AuthPrincipal principal = new AuthPrincipal(
                                user.getId(),
                                user.getEmail(),
                                user.getDisplayName(),
                                user.getRole(),
                                parsed.jti(),
                                parsed.expEpochSeconds()
                        );
                        String roleName = "ROLE_" + (user.getRole() == null ? "USER" : user.getRole().toUpperCase());
                        UsernamePasswordAuthenticationToken auth = new UsernamePasswordAuthenticationToken(
                                principal,
                                null,
                                List.of(new SimpleGrantedAuthority(roleName))
                        );
                        SecurityContextHolder.getContext().setAuthentication(auth);
                    }
                }
            }
        }
        filterChain.doFilter(request, response);
    }
}
