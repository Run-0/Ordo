package com.ordo.gateway;

import com.ordo.common.TraceIdFilter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.data.redis.connection.RedisConnection;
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

@WebMvcTest(HealthController.class)
@Import(TraceIdFilter.class)
class HealthControllerTest {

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
                .thenReturn(List.of("0.8.0"));
        when(redisTemplate.execute(any(RedisCallback.class))).thenReturn("PONG");
        when(pythonAgentHealthClient.checkHealth(eq("trace-java-001")))
                .thenReturn(Map.of("ok", true, "status", "up", "service", "ordo-agent-python", "traceId", "trace-java-001"));

        mockMvc.perform(get("/api/health").header("X-Trace-Id", "trace-java-001"))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Trace-Id", "trace-java-001"))
                .andExpect(jsonPath("$.ok").value(true))
                .andExpect(jsonPath("$.traceId").value("trace-java-001"))
                .andExpect(jsonPath("$.checks.postgres.ok").value(true))
                .andExpect(jsonPath("$.checks.redis.ok").value(true))
                .andExpect(jsonPath("$.checks.pythonAgent.ok").value(true));
    }

    @Test
    void healthReturns503WhenPythonAgentDown() throws Exception {
        when(jdbcTemplate.queryForObject("SELECT 1", Integer.class)).thenReturn(1);
        when(jdbcTemplate.queryForList("SELECT extversion FROM pg_extension WHERE extname = 'vector'", String.class))
                .thenReturn(List.of("0.8.0"));
        when(redisTemplate.execute(any(RedisCallback.class))).thenReturn("PONG");
        when(pythonAgentHealthClient.checkHealth(any()))
                .thenReturn(Map.of("ok", false, "status", "down", "error", "Connection refused"));

        mockMvc.perform(get("/api/health"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.ok").value(false))
                .andExpect(jsonPath("$.status").value("degraded"))
                .andExpect(jsonPath("$.checks.pythonAgent.ok").value(false));
    }
}
