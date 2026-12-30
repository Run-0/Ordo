package com.ordo.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.web.reactive.function.client.ClientResponse;
import org.springframework.web.reactive.function.client.ExchangeFunction;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.List;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class PythonClientsGuardTest {

    @Test
    void applyStreamDeadlinesEnforcesHardWallClockDeadlineOnTricklingStream() {
        Flux<ServerSentEvent<String>> trickling = Flux.interval(Duration.ofMillis(30))
                .map(i -> ServerSentEvent.<String>builder().event("delta").data("chunk-" + i).build());

        Flux<ServerSentEvent<String>> guarded = PythonWorkflowClient.applyStreamDeadlines(
                trickling,
                Duration.ofMillis(500),
                Duration.ofMillis(140)
        );

        assertThatThrownBy(() -> guarded.collectList().block(Duration.ofSeconds(3)))
                .hasCauseInstanceOf(TimeoutException.class);
    }

    @Test
    void applyStreamDeadlinesCompletesNormallyForFastStream() {
        Flux<ServerSentEvent<String>> fast = Flux.just(
                ServerSentEvent.<String>builder().event("delta").data("a").build(),
                ServerSentEvent.<String>builder().event("result").data("{}").build()
        );

        List<ServerSentEvent<String>> events = PythonWorkflowClient.applyStreamDeadlines(
                fast,
                Duration.ofSeconds(5),
                Duration.ofSeconds(10)
        ).collectList().block(Duration.ofSeconds(2));

        assertThat(events).hasSize(2);
    }

    @Test
    void indexSourceSanitizesWebClientResponseErrorWithoutLeakingInternalUrl() {
        ExchangeFunction exchange = req -> Mono.just(
                ClientResponse.create(HttpStatus.BAD_REQUEST)
                        .header(HttpHeaders.CONTENT_TYPE, MediaType.APPLICATION_JSON_VALUE)
                        .body("{\"ok\":false,\"error\":\"嵌入接口鉴权失败，请检查密钥\"}")
                        .build()
        );
        WebClient wc = WebClient.builder().baseUrl("http://agent-python:8001").exchangeFunction(exchange).build();
        OrdoProperties props = new OrdoProperties("tok", null, null, null, null);
        PythonRagClient client = new PythonRagClient(wc, props, new ObjectMapper());

        assertThatThrownBy(() -> client.indexSource(1L, "src-1", "trace-1"))
                .isInstanceOf(ApiException.class)
                .satisfies(ex -> {
                    ApiException ae = (ApiException) ex;
                    assertThat(ae.getStatus()).isEqualTo(HttpStatus.BAD_REQUEST);
                    assertThat(ae.getMessage()).contains("嵌入接口鉴权失败");
                    assertThat(ae.getMessage()).doesNotContain("agent-python:8001");
                    assertThat(ae.getMessage()).doesNotContain("/internal/rag");
                });
    }

    @Test
    void aiSseExecutorUsesCallerRunsPolicyAndRestoresCallerMdc() {
        AsyncConfig cfg = new AsyncConfig();
        ThreadPoolTaskExecutor exec = (ThreadPoolTaskExecutor) cfg.aiSseExecutor();
        try {
            assertThat(exec.getThreadPoolExecutor().getRejectedExecutionHandler())
                    .isInstanceOf(ThreadPoolExecutor.CallerRunsPolicy.class);

            MDC.put("traceId", "caller-trace");
            AtomicReference<String> innerTrace = new AtomicReference<>();
            Runnable decorated = () -> innerTrace.set(MDC.get("traceId"));
            exec.submit(decorated).get();
            assertThat(innerTrace.get()).isEqualTo("caller-trace");
            assertThat(MDC.get("traceId")).isEqualTo("caller-trace");
        } catch (Exception ex) {
            throw new RuntimeException(ex);
        } finally {
            MDC.clear();
            exec.shutdown();
        }
    }
}
