package com.ordo.gateway;

import com.ordo.common.TraceIdFilter;
import com.ordo.modules.connection.service.EmbeddingService;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.util.Map;
import java.util.UUID;

/**
 * Listens for committed source create/update/import events and asynchronously triggers
 * Python RAG chunking + indexing without blocking or failing the user's HTTP transaction.
 */
@Component
public class SourceIndexEventListener {

    private static final Logger log = LoggerFactory.getLogger(SourceIndexEventListener.class);

    private final PythonRagClient pythonRagClient;
    private final EmbeddingService embeddingService;

    public SourceIndexEventListener(PythonRagClient pythonRagClient) {
        this(pythonRagClient, null);
    }

    @Autowired
    public SourceIndexEventListener(PythonRagClient pythonRagClient, EmbeddingService embeddingService) {
        this.pythonRagClient = pythonRagClient;
        this.embeddingService = embeddingService;
    }

    @Async("ragIndexExecutor")
    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT, fallbackExecution = false)
    public void onSourceIndexRequested(SourceIndexRequestedEvent event) {
        if (event == null || event.sourceId() == null || event.sourceId().isBlank()) {
            return;
        }
        String existingTrace = MDC.get(TraceIdFilter.TRACE_ID_MDC_KEY);
        boolean generated = (existingTrace == null || existingTrace.isBlank());
        String traceId = generated ? UUID.randomUUID().toString().replace("-", "") : existingTrace;
        if (generated) {
            MDC.put(TraceIdFilter.TRACE_ID_MDC_KEY, traceId);
        }
        EmbeddingService.ResolvedEmbeddingConfig embCfg = null;
        long startedNs = System.nanoTime();
        try {
            Map<String, Object> result;
            if (embeddingService != null) {
                embCfg = embeddingService.resolveActiveEmbeddingConfig(event.userId());
                Map<String, Object> embPayload = embeddingService.resolveInternalPayload(event.userId());
                if (embPayload != null) {
                    result = pythonRagClient.indexSource(event.userId(), event.sourceId(), embPayload, traceId);
                } else {
                    result = pythonRagClient.indexSource(event.userId(), event.sourceId(), traceId);
                }
                int elapsedMs = (int) Math.max(1L, (System.nanoTime() - startedNs) / 1_000_000L);
                embeddingService.recordSingleSourceIndexUsage(event.userId(), embCfg, result, traceId, true, null, elapsedMs);
            } else {
                result = pythonRagClient.indexSource(event.userId(), event.sourceId(), traceId);
            }
            log.info(
                    "Async RAG index succeeded action={} userId={} sourceId={} status={} children={}",
                    event.action(),
                    event.userId(),
                    event.sourceId(),
                    result != null ? result.get("indexStatus") : "unknown",
                    result != null ? result.get("childCount") : "unknown"
            );
        } catch (Exception ex) {
            if (embeddingService != null && embCfg != null && "custom".equals(embCfg.mode())) {
                int elapsedMs = (int) Math.max(1L, (System.nanoTime() - startedNs) / 1_000_000L);
                embeddingService.recordSingleSourceIndexUsage(event.userId(), embCfg, null, traceId, false, ex.getMessage(), elapsedMs);
            }
            log.warn(
                    "Async RAG index failed (will fall back to on-demand indexing) action={} userId={} sourceId={} error={}",
                    event.action(),
                    event.userId(),
                    event.sourceId(),
                    ex.getMessage()
            );
        } finally {
            if (generated) {
                MDC.remove(TraceIdFilter.TRACE_ID_MDC_KEY);
            }
        }
    }
}
