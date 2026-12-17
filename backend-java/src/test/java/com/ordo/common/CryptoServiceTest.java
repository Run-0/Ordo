package com.ordo.common;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class CryptoServiceTest {

    private final CryptoService crypto = new CryptoService(new OrdoProperties("tok", null, null, null, null));

    @Test
    void encryptAndDecryptRoundTripWithUniqueSaltAndIv() {
        String plain = "sk-deepseek-live-secret-1234567890abcdef";
        String c1 = crypto.encryptSecret(plain, 101L, "DeepSeek");
        String c2 = crypto.encryptSecret(plain, 101L, "DeepSeek");

        assertThat(c1).startsWith("v1:");
        assertThat(c1).isNotEqualTo(c2);
        assertThat(c1).doesNotContain(plain);
        assertThat(crypto.decryptSecret(c1, 101L, "DeepSeek")).isEqualTo(plain);
        assertThat(crypto.decryptSecret(c2, 101L, "DeepSeek")).isEqualTo(plain);
    }

    @Test
    void rejectsCrossTenantOrCrossProviderAadTampering() {
        String envelope = crypto.encryptSecret("sk-secret-key-1234567890abcd", 1L, "DeepSeek");

        // Wrong userId fails GCM AAD auth
        assertThatThrownBy(() -> crypto.decryptSecret(envelope, 2L, "DeepSeek"))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("解密失败");

        // Wrong providerId fails GCM AAD auth
        assertThatThrownBy(() -> crypto.decryptSecret(envelope, 1L, "OpenAI"))
                .isInstanceOf(ApiException.class)
                .hasMessageContaining("解密失败");
    }

    @Test
    void rejectsTamperedCiphertextAndMasksHint() {
        String envelope = crypto.encryptSecret("sk-secret-key-1234567890abcd", 5L, "Qwen");
        String tampered = envelope.substring(0, envelope.length() - 2) + "AA";
        assertThatThrownBy(() -> crypto.decryptSecret(tampered, 5L, "Qwen"))
                .isInstanceOf(ApiException.class);

        assertThat(crypto.maskKeyHint("sk-1234567890abcdef")).isEqualTo("sk-12••••••cdef");
        assertThat(crypto.maskKeyHint("shortkey")).isEqualTo("••••••••");
    }

    @Test
    void validatesKeyFormatForStrictAndCustomProviders() {
        com.ordo.modules.connection.model.PresetProviders.validateKeyFormat("DeepSeek", "sk-1234567890abcdefghij");
        com.ordo.modules.connection.model.PresetProviders.validateKeyFormat("custom-1234", "any-custom-api-key-99");
        assertThatThrownBy(() -> com.ordo.modules.connection.model.PresetProviders.validateKeyFormat("DeepSeek", "bad"))
                .isInstanceOf(ApiException.class);
        assertThatThrownBy(() -> com.ordo.modules.connection.model.PresetProviders.validateKeyFormat("custom-1234", "bad key\0"))
                .isInstanceOf(ApiException.class);
    }
}
