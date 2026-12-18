package com.ordo.modules.connection.service;

import com.ordo.common.OrdoProperties;
import com.ordo.gateway.PythonRagClient;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.model.PresetProviders;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class EmbeddingServiceTest {

    private ConnectionService connectionService;
    private ConnectionRepository repository;
    private PythonRagClient pythonRagClient;
    private AiDailyBudgetService budgetService;
    private EmbeddingReindexWorker reindexWorker;
    private EmbeddingService service;

    @BeforeEach
    void setUp() {
        connectionService = mock(ConnectionService.class);
        repository = mock(ConnectionRepository.class);
        pythonRagClient = mock(PythonRagClient.class);
        budgetService = mock(AiDailyBudgetService.class);
        reindexWorker = mock(EmbeddingReindexWorker.class);
        OrdoProperties props = new OrdoProperties(
                "dev-token",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );
        when(budgetService.currentDbDayKey()).thenReturn("2026-12-18");
        when(reindexWorker.getProgressSnapshot(1L)).thenReturn(Map.of("running", false, "processed", 0, "total", 0));

        service = new EmbeddingService(
                connectionService,
                repository,
                pythonRagClient,
                budgetService,
                props,
                reindexWorker
        );
    }

    @Test
    void candidateFilterRecognizesEmbeddingAndExcludesReranker() {
        List<String> candidates = PresetProviders.filterEmbeddingCandidateModels(
                "SiliconFlow",
                List.of("Qwen/Qwen2.5-72B-Instruct", "BAAI/bge-reranker-v2-m3", "BAAI/bge-m3", "custom-embed-v1")
        );
        assertThat(candidates).contains("BAAI/bge-m3", "custom-embed-v1", "BAAI/bge-large-zh-v1.5");
        assertThat(candidates).doesNotContain("Qwen/Qwen2.5-72B-Instruct", "BAAI/bge-reranker-v2-m3");
    }

    @Test
    void saveEmbeddingRequiresConfirmationWhenExistingSourcesPresent() {
        when(repository.getUserMeta(1L)).thenReturn(Map.of());
        when(connectionService.resolveProviderCredential(1L, "SiliconFlow"))
                .thenReturn(new ConnectionService.ResolvedProviderCredential(
                        "SiliconFlow", "硅基流动", "https://api.siliconflow.cn/v1", "sk-live", false, List.of("BAAI/bge-m3")
                ));
        when(pythonRagClient.probeEmbedding(any(), anyString()))
                .thenReturn(Map.of("ok", true, "dimension", 1024, "promptTokens", 6, "totalTokens", 6, "estimatedCny", 0.000003, "latencyMs", 120));
        when(repository.getSourceIndexStats(eq(1L), anyString(), anyInt()))
                .thenReturn(Map.of("totalSources", 5, "syncedSources", 5, "pendingSources", 0, "failedSources", 0, "staleSources", 0));

        Map<String, Object> first = service.saveEmbeddingConfig(1L, Map.of(
                "mode", "custom",
                "providerId", "SiliconFlow",
                "model", "BAAI/bge-m3",
                "confirmReindex", false
        ));

        assertThat(first.get("saved")).isEqualTo(false);
        assertThat(first.get("needsConfirmation")).isEqualTo(true);
        assertThat(first.get("detectedDimension")).isEqualTo(1024);
        assertThat(first.get("totalSources")).isEqualTo(5);
        verify(repository, never()).upsertUserMeta(eq(1L), eq(EmbeddingService.META_EMBEDDING_MODE), anyString());
        verify(repository).insertUsageLog(
                eq(1L), anyString(), eq("2026-12-18"), eq("SiliconFlow"), eq("BAAI/bge-m3"),
                eq("success"), eq(6), eq(0), eq(6), any(), isNull(), eq("embedding_probe"), anyString(), isNull(), eq(120)
        );
    }

    @Test
    void confirmedSwitchPersistsMetaMarksPendingAndLaunchesAsyncReindex() {
        when(repository.getUserMeta(1L)).thenReturn(Map.of());
        when(connectionService.resolveProviderCredential(1L, "SiliconFlow"))
                .thenReturn(new ConnectionService.ResolvedProviderCredential(
                        "SiliconFlow", "硅基流动", "https://api.siliconflow.cn/v1", "sk-live", false, List.of("BAAI/bge-m3")
                ));
        when(pythonRagClient.probeEmbedding(any(), anyString()))
                .thenReturn(Map.of("ok", true, "dimension", 1024, "promptTokens", 6, "totalTokens", 6, "estimatedCny", 0.000003, "latencyMs", 95));
        when(repository.getSourceIndexStats(eq(1L), anyString(), anyInt()))
                .thenReturn(Map.of("totalSources", 2, "syncedSources", 2, "pendingSources", 0, "failedSources", 0, "staleSources", 0));
        when(repository.listSourceIdsNeedingIndex(1L, "BAAI/bge-m3", 1024, false))
                .thenReturn(List.of("src_1", "src_2"));
        when(connectionService.listProviderCatalogs(1L)).thenReturn(List.of());

        Map<String, Object> saved = service.saveEmbeddingConfig(1L, Map.of(
                "mode", "custom",
                "providerId", "SiliconFlow",
                "model", "BAAI/bge-m3",
                "confirmReindex", true
        ));

        assertThat(saved.get("saved")).isEqualTo(true);
        assertThat(saved.get("reindexStarted")).isEqualTo(true);
        verify(repository).upsertUserMeta(1L, EmbeddingService.META_EMBEDDING_MODE, "custom");
        verify(repository).upsertUserMeta(1L, EmbeddingService.META_EMBEDDING_PROVIDER_ID, "SiliconFlow");
        verify(repository).upsertUserMeta(1L, EmbeddingService.META_EMBEDDING_MODEL, "BAAI/bge-m3");
        verify(repository).upsertUserMeta(1L, EmbeddingService.META_EMBEDDING_DIM, "1024");
        verify(repository).markAllSourcesPending(1L);
        verify(reindexWorker).reindexUserSourcesAsync(
                eq(1L), eq("BAAI/bge-m3"), eq(1024), eq("SiliconFlow"), eq(true), any(), eq(List.of("src_1", "src_2")), anyString()
        );
    }

    @Test
    void changingOnlyDimensionOnSameModelRequiresConfirmationAndPersistsRequestedDim() {
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                EmbeddingService.META_EMBEDDING_MODE, "custom",
                EmbeddingService.META_EMBEDDING_PROVIDER_ID, "Zhipu",
                EmbeddingService.META_EMBEDDING_MODEL, "embedding-3",
                EmbeddingService.META_EMBEDDING_DIM, "2048"
        ));
        when(connectionService.resolveProviderCredential(1L, "Zhipu"))
                .thenReturn(new ConnectionService.ResolvedProviderCredential(
                        "Zhipu", "智谱 GLM", "https://open.bigmodel.cn/api/paas/v4", "sk-zhipu", false, List.of("embedding-3")
                ));
        when(pythonRagClient.probeEmbedding(any(), anyString()))
                .thenReturn(Map.of("ok", true, "dimension", 1024, "promptTokens", 6, "totalTokens", 6, "estimatedCny", 0.000003, "latencyMs", 110));
        when(repository.getSourceIndexStats(eq(1L), anyString(), anyInt()))
                .thenReturn(Map.of("totalSources", 4, "syncedSources", 4, "pendingSources", 0, "failedSources", 0, "staleSources", 0));

        Map<String, Object> res = service.saveEmbeddingConfig(1L, Map.of(
                "mode", "custom",
                "providerId", "Zhipu",
                "model", "embedding-3",
                "requestedDimension", 1024,
                "confirmReindex", false
        ));

        assertThat(res.get("saved")).isEqualTo(false);
        assertThat(res.get("needsConfirmation")).isEqualTo(true);
        assertThat(res.get("detectedDimension")).isEqualTo(1024);
        assertThat(res.get("requestedDimension")).isEqualTo(1024);
        assertThat(res.get("currentDimension")).isEqualTo(2048);
    }

    @Test
    void deletedOrClearedBoundProviderFlagsInvalidAndDegradesPayloadToDisabled() {
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                EmbeddingService.META_EMBEDDING_MODE, "custom",
                EmbeddingService.META_EMBEDDING_PROVIDER_ID, "SiliconFlow",
                EmbeddingService.META_EMBEDDING_MODEL, "BAAI/bge-m3",
                EmbeddingService.META_EMBEDDING_DIM, "1024"
        ));
        when(connectionService.resolveProviderCredential(1L, "SiliconFlow")).thenReturn(null);
        when(connectionService.listProviderCatalogs(1L)).thenReturn(List.of());
        when(repository.getSourceIndexStats(1L, "BAAI/bge-m3", 1024))
                .thenReturn(Map.of("totalSources", 3, "syncedSources", 3, "pendingSources", 0, "failedSources", 0, "staleSources", 0));

        Map<String, Object> status = service.getEmbeddingStatus(1L);
        assertThat(status.get("providerInvalid")).isEqualTo(true);
        assertThat(String.valueOf(status.get("warning"))).contains("SiliconFlow");

        Map<String, Object> internalPayload = service.resolveInternalPayload(1L);
        assertThat(internalPayload).containsEntry("mode", "disabled");
    }

    @Test
    void reindexWorkerTracksProgressAndIsolatesSingleSourceFailureWithoutRetry() {
        EmbeddingReindexWorker realWorker = new EmbeddingReindexWorker(repository, pythonRagClient, budgetService, null);
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                EmbeddingService.META_EMBEDDING_MODE, "custom",
                EmbeddingService.META_EMBEDDING_MODEL, "BAAI/bge-m3"
        ));
        when(pythonRagClient.indexSource(eq(1L), eq("src_1"), any(), anyString()))
                .thenReturn(Map.of("ok", true, "promptTokens", 40, "totalTokens", 40, "estimatedCny", 0.00002, "embedLatencyMs", 88));
        when(pythonRagClient.indexSource(eq(1L), eq("src_2"), any(), anyString()))
                .thenThrow(new RuntimeException("HTTP 429 rate limit"));

        realWorker.runReindexSync(
                1L, "BAAI/bge-m3", "SiliconFlow", true,
                Map.of("mode", "custom", "model", "BAAI/bge-m3"),
                List.of("src_1", "src_2"),
                "trace-test"
        );

        Map<String, Object> snap = realWorker.getProgressSnapshot(1L);
        assertThat(snap.get("running")).isEqualTo(false);
        assertThat(snap.get("processed")).isEqualTo(2);
        assertThat(snap.get("succeeded")).isEqualTo(1);
        assertThat(snap.get("failed")).isEqualTo(1);
        verify(repository).insertUsageLog(
                eq(1L), anyString(), eq("2026-12-18"), eq("SiliconFlow"), eq("BAAI/bge-m3"),
                eq("success"), eq(40), eq(0), eq(40), any(), isNull(), eq("embedding_index"), eq("trace-test"), isNull(), eq(88)
        );
        verify(repository).insertUsageLog(
                eq(1L), anyString(), eq("2026-12-18"), eq("SiliconFlow"), eq("BAAI/bge-m3"),
                eq("failed"), eq(0), eq(0), eq(0), any(), anyString(), eq("embedding_index"), eq("trace-test"), isNull(), anyInt()
        );
    }
}
