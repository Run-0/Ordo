package com.ordo.gateway;

import com.ordo.common.TraceIdFilter;
import com.ordo.modules.workspace.event.SourceIndexRequestedEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.scheduling.annotation.Async;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.lang.reflect.Method;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class SourceIndexEventListenerTest {

    @AfterEach
    void clearMdc() {
        MDC.clear();
    }

    @Test
    void listenerHasAsyncAndAfterCommitAnnotations() throws Exception {
        Method method = SourceIndexEventListener.class.getMethod(
                "onSourceIndexRequested",
                SourceIndexRequestedEvent.class
        );
        Async async = method.getAnnotation(Async.class);
        TransactionalEventListener tx = method.getAnnotation(TransactionalEventListener.class);
        assertNotNull(async);
        assertEquals("ragIndexExecutor", async.value());
        assertNotNull(tx);
        assertEquals(TransactionPhase.AFTER_COMMIT, tx.phase());
    }

    @Test
    void forwardsExistingTraceIdToPythonRagClient() {
        PythonRagClient client = mock(PythonRagClient.class);
        when(client.indexSource(eq(7L), eq("src_1"), eq("trace-abc-123")))
                .thenReturn(Map.of("ok", true, "indexStatus", "indexed", "childCount", 3));
        SourceIndexEventListener listener = new SourceIndexEventListener(client);

        MDC.put(TraceIdFilter.TRACE_ID_MDC_KEY, "trace-abc-123");
        listener.onSourceIndexRequested(new SourceIndexRequestedEvent(7L, "src_1", "create"));

        verify(client).indexSource(7L, "src_1", "trace-abc-123");
        assertEquals("trace-abc-123", MDC.get(TraceIdFilter.TRACE_ID_MDC_KEY));
    }

    @Test
    void isolatesExceptionsWhenPythonUnavailable() {
        PythonRagClient client = mock(PythonRagClient.class);
        when(client.indexSource(eq(7L), eq("src_2"), anyString()))
                .thenThrow(new RuntimeException("Connection refused"));
        SourceIndexEventListener listener = new SourceIndexEventListener(client);

        assertDoesNotThrow(() ->
                listener.onSourceIndexRequested(new SourceIndexRequestedEvent(7L, "src_2", "update")));
        assertNull(MDC.get(TraceIdFilter.TRACE_ID_MDC_KEY));
    }

    @Test
    void ignoresBlankSourceId() {
        PythonRagClient client = mock(PythonRagClient.class);
        SourceIndexEventListener listener = new SourceIndexEventListener(client);

        listener.onSourceIndexRequested(new SourceIndexRequestedEvent(7L, "   ", "create"));
        verifyNoInteractions(client);
    }
}
