package com.ordo.modules.ai.service;

import com.ordo.modules.connection.service.ConnectionRepository;
import com.ordo.modules.connection.service.ConnectionService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class AiUsageSupportTest {

    @Mock
    private ConnectionRepository connectionRepository;

    @Test
    void persistAndSumUsageParsesStringCnyPreservesTtftAndExcludesEmbeddingFromLlmBudget() {
        ConnectionService.ResolvedLlmConfig active = new ConnectionService.ResolvedLlmConfig(
                "DeepSeek", "DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat", "sk-secret"
        );
        List<Map<String, Object>> records = List.of(
                Map.of(
                        "requestId", "req-vid-1",
                        "status", "success",
                        "promptTokens", 1200,
                        "completionTokens", 300,
                        "estimatedCny", "0.0123456",
                        "ttftMs", 420,
                        "latencyMs", 2100
                ),
                Map.of(
                        "requestId", "req-emb-1",
                        "status", "success",
                        "promptTokens", 100,
                        "completionTokens", 0,
                        "estimatedCny", 0.005,
                        "taskLabel", "embedding_query"
                )
        );

        BigDecimal total = AiUsageSupport.persistAndSumUsage(
                connectionRepository, 7L, "2027-01-02", active, "视频分镜策划", "trace-1", records
        );

        assertEquals(new BigDecimal("0.012346"), total);
        verify(connectionRepository).insertUsageLog(
                eq(7L), eq("req-vid-1"), eq("2027-01-02"), eq("DeepSeek"), eq("deepseek-chat"),
                eq("success"), eq(1200), eq(300), eq(1500),
                eq(new BigDecimal("0.012346")), isNull(), eq("视频分镜策划"), eq("trace-1"),
                eq(420), eq(2100)
        );
        verify(connectionRepository).insertUsageLog(
                eq(7L), eq("req-emb-1"), eq("2027-01-02"), eq("DeepSeek"), eq("deepseek-chat"),
                eq("success"), eq(100), eq(0), eq(100),
                eq(new BigDecimal("0.005000")), isNull(), eq("embedding_query"), eq("trace-1"),
                isNull(), isNull()
        );
    }

    @Test
    void persistAndSumUsageFallsBackToVlmWhenActiveLlmIsNull() {
        BigDecimal total = AiUsageSupport.persistAndSumUsage(
                connectionRepository,
                9L,
                "2027-01-02",
                null,
                "vlm",
                "vlm",
                "视频VLM看图精修",
                "trace-vlm",
                List.of(Map.of(
                        "requestId", "req-vlm-1",
                        "status", "success",
                        "promptTokens", 800,
                        "completionTokens", 200,
                        "estimatedCny", new BigDecimal("0.025"),
                        "ttftMs", 610,
                        "latencyMs", 1800
                ))
        );

        assertEquals(new BigDecimal("0.025000"), total);
        verify(connectionRepository).insertUsageLog(
                eq(9L), eq("req-vlm-1"), eq("2027-01-02"), eq("vlm"), eq("vlm"),
                eq("success"), eq(800), eq(200), eq(1000),
                eq(new BigDecimal("0.025000")), isNull(), eq("视频VLM看图精修"), eq("trace-vlm"),
                eq(610), eq(1800)
        );
    }
}
