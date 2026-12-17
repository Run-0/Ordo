package com.ordo.modules.auth.controller;

import com.ordo.common.GlobalExceptionHandler;
import com.ordo.common.OrdoProperties;
import com.ordo.modules.auth.service.AuthService;
import com.ordo.security.JwtAuthenticationFilter;
import com.ordo.security.JwtTokenService;
import com.ordo.security.SecurityConfig;
import com.ordo.modules.auth.mapper.UserMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AuthController.class)
@Import({
        AuthController.class,
        GlobalExceptionHandler.class,
        SecurityConfig.class,
        JwtAuthenticationFilter.class,
        AuthControllerTest.TestConfig.class
})
class AuthControllerTest {

    @Configuration
    static class TestConfig {
        @Bean
        OrdoProperties ordoProperties() {
            return new OrdoProperties(
                    "tok",
                    null,
                    new OrdoProperties.Auth("jwt-secret-key-at-least-32-bytes-long", "otp-secret-key-32-bytes", "0".repeat(64),
                            900, 1209600, "false", false, "", false),
                    null,
                    null
            );
        }
    }

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private AuthService authService;

    @MockitoBean
    private JwtTokenService jwtTokenService;

    @MockitoBean
    private UserMapper userMapper;

    @Test
    void meReturns401WithoutBearerToken() throws Exception {
        mockMvc.perform(get("/api/auth/me"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error").value("请先登录后再访问工作台。"));
    }

    @Test
    void devInboxReturns404WhenDisabled() throws Exception {
        mockMvc.perform(get("/api/auth/dev-inbox"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").exists());
    }

    @Test
    void loginSetsRefreshCookieAndReturnsToken() throws Exception {
        when(authService.login(any(), eq("alice@example.com"), eq("Password123!")))
                .thenReturn(new AuthService.SessionResult(
                        "access-jwt-token",
                        900,
                        Map.of("id", 1L, "email", "alice@example.com", "displayName", "Alice", "role", "user"),
                        "sw_refresh=opaque-token; HttpOnly; SameSite=Lax; Path=/api/auth; Max-Age=1209600"
                ));

        mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"alice@example.com\",\"password\":\"Password123!\"}"))
                .andExpect(status().isOk())
                .andExpect(header().string("Set-Cookie", org.hamcrest.Matchers.containsString("sw_refresh=")))
                .andExpect(jsonPath("$.accessToken").value("access-jwt-token"))
                .andExpect(jsonPath("$.user.email").value("alice@example.com"));
    }

    @Test
    void registerRejectsUnexpectedKeys() throws Exception {
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"a@b.com\",\"role\":\"admin\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("注册请求参数无效。"));
    }
}
