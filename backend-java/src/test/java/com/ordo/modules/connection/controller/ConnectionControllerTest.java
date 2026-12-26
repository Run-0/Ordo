package com.ordo.modules.connection.controller;

import com.ordo.common.ApiException;
import com.ordo.common.GlobalExceptionHandler;
import com.ordo.modules.auth.mapper.UserMapper;
import com.ordo.modules.connection.service.ConnectionService;
import com.ordo.security.AuthPrincipal;
import com.ordo.security.JwtAuthenticationFilter;
import com.ordo.security.JwtTokenService;
import com.ordo.security.SecurityConfig;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = ConnectionController.class)
@Import({
        ConnectionController.class,
        GlobalExceptionHandler.class,
        SecurityConfig.class,
        JwtAuthenticationFilter.class
})
class ConnectionControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private ConnectionService connectionService;

    @MockitoBean
    private JwtTokenService jwtTokenService;

    @MockitoBean
    private UserMapper userMapper;

    private UsernamePasswordAuthenticationToken authUser(long userId) {
        AuthPrincipal p = new AuthPrincipal(userId, "u@example.com", "U", "user", "jti-1", 9999999999L);
        return new UsernamePasswordAuthenticationToken(p, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
    }

    @Test
    void connectionStatusRequiresAuth() throws Exception {
        mockMvc.perform(get("/api/connection/status"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error").exists());
    }

    @Test
    void guardRejectsOutOfRangeLimitAndAcceptsNullUnlimited() throws Exception {
        mockMvc.perform(post("/api/connection/guard")
                        .with(authentication(authUser(1L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"dailyLimitCny\":1500}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("每日防刷上限须为空或 0 到 1000 之间的有效数字。"));

        when(connectionService.updateGuard(eq(1L), eq((BigDecimal) null)))
                .thenReturn(Map.of("configured", false, "usageSummary", Map.of("unlimited", true)));

        mockMvc.perform(post("/api/connection/guard")
                        .with(authentication(authUser(1L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"dailyLimitCny\":null}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.usageSummary.unlimited").value(true));
    }

    @Test
    void logsValidatesLimitAndStatus() throws Exception {
        mockMvc.perform(get("/api/connection/logs?limit=0")
                        .with(authentication(authUser(1L))))
                .andExpect(status().isBadRequest());

        mockMvc.perform(get("/api/connection/logs?limit=20&status=invalid")
                        .with(authentication(authUser(1L))))
                .andExpect(status().isBadRequest());
    }

    @Test
    void unlockPropagates409WhenActiveTaskRunning() throws Exception {
        when(connectionService.unlockStaleLock(1L))
                .thenThrow(new ApiException(HttpStatus.CONFLICT, "后台仍有 AI 任务正在运行，请等待完成，不能强制解除保护锁。", "REQUEST_LOCKED"));

        mockMvc.perform(post("/api/connection/unlock")
                        .with(authentication(authUser(1L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("REQUEST_LOCKED"));
    }

    @Test
    void saveProviderAllowsApiProtocolField() throws Exception {
        when(connectionService.saveProvider(eq(1L), org.mockito.ArgumentMatchers.anyMap()))
                .thenReturn(Map.of("savedProviderId", "OpenAI"));

        mockMvc.perform(post("/api/connection/provider")
                        .with(authentication(authUser(1L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"id\":\"OpenAI\",\"baseUrl\":\"https://relay.example.com/v1\",\"apiProtocol\":\"openai_responses\",\"syncModels\":false}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.savedProviderId").value("OpenAI"));
    }
}
