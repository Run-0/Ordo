package com.ordo.common;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class SsrfGuardTest {

    private final SsrfGuard guard = new SsrfGuard();

    @Test
    void allowsAndNormalizesValidPublicHttpsUrls() {
        assertThat(guard.normalizeAndValidateBaseUrl("https://api.deepseek.com/chat/completions/", false))
                .isEqualTo("https://api.deepseek.com");
        assertThat(guard.normalizeAndValidateBaseUrl("https://relay.example.com/v1/responses/", false))
                .isEqualTo("https://relay.example.com/v1");
        assertThat(guard.normalizeAndValidateBaseUrl("https://dashscope.aliyuncs.com/compatible-mode/v1/", false))
                .isEqualTo("https://dashscope.aliyuncs.com/compatible-mode/v1");
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "http://api.deepseek.com",
            "http://127.0.0.1:8001",
            "https://127.0.0.1:8001",
            "https://localhost/v1",
            "https://localhost./v1",
            "https://foo.localhost/v1",
            "https://foo.localhost./v1",
            "https://metadata.google.internal./v1",
            "https://127.1/v1",
            "https://0177.0.0.1/v1",
            "https://0x7f.0.0.1/v1",
            "https://api.openai.com:99999/v1",
            "https://api.openai.com:0/v1",
            "https://[::1]/v1",
            "https://[::ffff:127.0.0.1]/v1",
            "https://10.0.0.5/v1",
            "https://172.16.0.2/v1",
            "https://192.168.1.10/v1",
            "https://169.254.169.254/latest/meta-data",
            "https://100.100.100.200/latest/meta-data",
            "https://2130706433/v1",
            "https://0x7f000001/v1",
            "https://agent-python:8001",
            "https://postgres:5432",
            "https://redis:6379",
            "https://service.internal/v1",
            "https://mybox.local/v1",
            "https://user:pass@api.openai.com/v1",
            "https://api.openai.com/v1?foo=bar",
            "https://api.openai.com/v1#frag"
    })
    void blocksPrivateLoopbackMetadataContainerAndMalformedUrls(String url) {
        assertThatThrownBy(() -> guard.normalizeAndValidateBaseUrl(url, false))
                .isInstanceOf(ApiException.class);
    }
}
