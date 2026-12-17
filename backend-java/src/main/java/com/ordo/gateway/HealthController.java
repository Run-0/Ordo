package com.ordo.gateway;

import com.ordo.common.OrdoProperties;
import com.ordo.common.TraceIdFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.RedisConnection;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
public class HealthController {

    private static final Logger log = LoggerFactory.getLogger(HealthController.class);

    private final JdbcTemplate jdbcTemplate;
    private final StringRedisTemplate redisTemplate;
    private final PythonAgentHealthClient pythonAgentHealthClient;
    private final OrdoProperties properties;

    public HealthController(
            JdbcTemplate jdbcTemplate,
            StringRedisTemplate redisTemplate,
            PythonAgentHealthClient pythonAgentHealthClient,
            OrdoProperties properties
    ) {
        this.jdbcTemplate = jdbcTemplate;
        this.redisTemplate = redisTemplate;
        this.pythonAgentHealthClient = pythonAgentHealthClient;
        this.properties = properties;
    }

    @GetMapping("/api/health")
    public ResponseEntity<Map<String, Object>> health(HttpServletRequest request) {
        String traceId = String.valueOf(request.getAttribute(TraceIdFilter.TRACE_ID_MDC_KEY));

        Map<String, Object> postgres = checkPostgres();
        Map<String, Object> redis = checkRedis();
        Map<String, Object> pythonAgent = pythonAgentHealthClient.checkHealth(traceId);

        boolean coreUp = Boolean.TRUE.equals(postgres.get("ok"))
                && Boolean.TRUE.equals(redis.get("ok"));
        boolean allUp = coreUp && Boolean.TRUE.equals(pythonAgent.get("ok"));

        Map<String, Object> checks = new LinkedHashMap<>();
        checks.put("postgres", postgres);
        checks.put("redis", redis);
        checks.put("pythonAgent", pythonAgent);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("ok", coreUp);
        body.put("authMode", "multi_tenant");
        body.put("mailMode", properties.mail().mode());
        body.put("mode", "template");
        body.put("platformConnected", false);
        body.put("service", "ordo-backend");
        body.put("status", allUp ? "up" : (coreUp ? "degraded" : "down"));
        body.put("traceId", traceId);
        body.put("timestamp", Instant.now().toString());
        body.put("checks", checks);

        log.info("Health check completed: status={}, pg={}, redis={}, python={}",
                body.get("status"), postgres.get("status"), redis.get("status"), pythonAgent.get("status"));

        return ResponseEntity
                .status(coreUp ? HttpStatus.OK : HttpStatus.SERVICE_UNAVAILABLE)
                .body(body);
    }

    private Map<String, Object> checkPostgres() {
        Map<String, Object> result = new LinkedHashMap<>();
        try {
            Integer ping = jdbcTemplate.queryForObject("SELECT 1", Integer.class);
            List<String> pgvectorVersions = jdbcTemplate.queryForList(
                    "SELECT extversion FROM pg_extension WHERE extname = 'vector'",
                    String.class
            );
            boolean pgvectorReady = !pgvectorVersions.isEmpty();
            boolean ok = Integer.valueOf(1).equals(ping) && pgvectorReady;
            result.put("ok", ok);
            result.put("status", ok ? "up" : "degraded");
            result.put("pgvector", pgvectorReady ? pgvectorVersions.get(0) : "missing");
        } catch (Exception ex) {
            result.put("ok", false);
            result.put("status", "down");
            result.put("error", ex.getMessage());
        }
        return result;
    }

    private Map<String, Object> checkRedis() {
        Map<String, Object> result = new LinkedHashMap<>();
        try {
            String pong = redisTemplate.execute((RedisConnection connection) -> connection.ping());
            boolean ok = "PONG".equalsIgnoreCase(pong);
            result.put("ok", ok);
            result.put("status", ok ? "up" : "down");
        } catch (Exception ex) {
            result.put("ok", false);
            result.put("status", "down");
            result.put("error", ex.getMessage());
        }
        return result;
    }
}
