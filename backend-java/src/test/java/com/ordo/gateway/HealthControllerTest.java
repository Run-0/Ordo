package com.ordo.gateway;

import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.security.servlet.SecurityAutoConfiguration;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.data.redis.core.RedisCallback;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = HealthController.class, excludeAutoConfiguration = SecurityAutoConfiguration.class)
@Import({HealthController.class, TraceIdFilter.class, HealthControllerTest.TestConfig.class})
class HealthControllerTest {

    @Configuration
    static class TestConfig {
        @Bean
        OrdoProperties ordoProperties() {
            return new OrdoProperties("test-token", null, null, null, null);
        }
    }

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private JdbcTemplate jdbcTemplate;

    @MockitoBean
    private StringRedisTemplate redisTemplate;

    @MockitoBean
    private PythonAgentHealthClient pythonAgentHealthClient;

    @Test
    void healthReturns200WhenAllDependenciesUp() throws Exception {
        when(jdbcTemplate.queryForObject("SELECT 1", Integer.class)).thenReturn(1);
        when(jdbcTemplate.queryForList("SELECT extversion FROM pg_extension WHERE extname = 'vector'", String.class))
                .thenReturn(List.of("1.0.0"));
        when(redisTemplate.execute(any(RedisCallback.class))).thenReturn("PONG");
        when(pythonAgentHealthClient.checkHealth(eq("trace-java-001")))
                .thenReturn(Map.of("ok", true, "status", "up", "service", "ordo-agent-python", "traceId", "trace-java-001"));

        mockMvc.perform(get("/api/health").header("X-Trace-Id", "trace-java-001"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ok").value(true))
                .andExpect(jsonPath("$.authMode").value("multi_tenant"))
                .andExpect(jsonPath("$.mailMode").value("console"))
                .andExpect(jsonPath("$.status").value("up"))
                .andExpect(jsonPath("$.checks.postgres.ok").value(true))
                .andExpect(jsonPath("$.checks.redis.ok").value(true))
                .andExpect(jsonPath("$.checks.pythonAgent.ok").value(true));
    }

    @Test
    void healthReturns200DegradedWhenPythonAgentDownButCoreUp() throws Exception {
        when(jdbcTemplate.queryForObject("SELECT 1", Integer.class)).thenReturn(1);
        when(jdbcTemplate.queryForList("SELECT extversion FROM pg_extension WHERE extname = 'vector'", String.class))
                .thenReturn(List.of("1.0.0"));
        when(redisTemplate.execute(any(RedisCallback.class))).thenReturn("PONG");
        when(pythonAgentHealthClient.checkHealth(any()))
                .thenReturn(Map.of("ok", false, "status", "down", "error", "Connection refused"));

        mockMvc.perform(get("/api/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ok").value(true))
                .andExpect(jsonPath("$.authMode").value("multi_tenant"))
                .andExpect(jsonPath("$.status").value("degraded"))
                .andExpect(jsonPath("$.checks.pythonAgent.ok").value(false));
    }

    @Test
    void healthReturns503WhenPostgresDown() throws Exception {
        when(jdbcTemplate.queryForObject("SELECT 1", Integer.class)).thenThrow(new RuntimeException("PG down"));
        when(redisTemplate.execute(any(RedisCallback.class))).thenReturn("PONG");
        when(pythonAgentHealthClient.checkHealth(any()))
                .thenReturn(Map.of("ok", true, "status", "up"));

        mockMvc.perform(get("/api/health"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.ok").value(false))
                .andExpect(jsonPath("$.status").value("down"));
    }
}
