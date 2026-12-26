package com.ordo.modules.connection.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.ordo.common.CryptoService;
import com.ordo.common.OrdoProperties;
import com.ordo.common.SsrfGuard;
import com.ordo.guard.AiConcurrencyLockService;
import com.ordo.guard.AiDailyBudgetService;
import com.ordo.modules.connection.model.PresetProviders;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ConnectionServiceTest {

    private ConnectionRepository repository;
    private CryptoService cryptoService;
    private SsrfGuard ssrfGuard;
    private ConnectionService service;

    @BeforeEach
    void setUp() {
        repository = mock(ConnectionRepository.class);
        cryptoService = mock(CryptoService.class);
        ssrfGuard = mock(SsrfGuard.class);
        ProviderHttpClient providerHttpClient = mock(ProviderHttpClient.class);
        AiConcurrencyLockService lockService = mock(AiConcurrencyLockService.class);
        AiDailyBudgetService budgetService = mock(AiDailyBudgetService.class);
        OrdoProperties props = new OrdoProperties(
                "dev-token",
                null,
                null,
                null,
                new OrdoProperties.Guard(new BigDecimal("5.0000"), "Asia/Shanghai", true, 500L)
        );

        when(budgetService.currentDbDayKey()).thenReturn("2026-12-18");
        when(repository.getUsageSummary(1L, "2026-12-18")).thenReturn(Map.of("unlimited", false, "dailyLimitCny", 5.0, "todaySpentCny", 0.0));
        when(lockService.inspectLock(1L)).thenReturn(null);
        when(ssrfGuard.normalizeAndValidateBaseUrl(any(), org.mockito.ArgumentMatchers.anyBoolean()))
                .thenAnswer(inv -> inv.getArgument(0));

        service = new ConnectionService(
                repository,
                cryptoService,
                ssrfGuard,
                providerHttpClient,
                lockService,
                budgetService,
                props,
                new ObjectMapper()
        );
    }

    @Test
    @SuppressWarnings("unchecked")
    void unconfiguredPresetsReturnEmptyModelLists() {
        when(repository.getUserMeta(1L)).thenReturn(Map.of());
        when(repository.listUserProviders(1L)).thenReturn(List.of());

        Map<String, Object> status = service.getStatus(1L);
        List<Map<String, Object>> providers = (List<Map<String, Object>>) status.get("providers");

        assertThat(providers).isNotEmpty();
        assertThat(providers).allSatisfy(p -> {
            assertThat((List<String>) p.get("models")).isEmpty();
            assertThat((List<String>) p.get("visibleModels")).isEmpty();
            assertThat(p.get("hasKey")).isEqualTo(false);
        });
        assertThat(PresetProviders.ALL.values()).allSatisfy(p -> assertThat(p.seedModels()).isEmpty());
    }

    @Test
    void clearKeyAlsoClearsCachedAndSelectedModels() {
        ConnectionRepository.ProviderRow savedOpenAi = new ConnectionRepository.ProviderRow(
                "OpenAI",
                "OpenAI",
                false,
                false,
                "https://api.openai.com/v1",
                "https://platform.openai.com/api-keys",
                List.of("gpt-5", "o4-mini"),
                List.of("gpt-5"),
                "enc-secret",
                "sk-***1234",
                "2026-12-18T00:00:00Z"
        );
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                "active_provider_id", "OpenAI",
                "active_model", "gpt-5"
        ));
        when(repository.listUserProviders(1L)).thenReturn(List.of(savedOpenAi));

        service.clearProviderOrDelete(1L, "OpenAI", "clearKey");

        ArgumentCaptor<ConnectionRepository.ProviderRow> captor = ArgumentCaptor.forClass(ConnectionRepository.ProviderRow.class);
        verify(repository).upsertProvider(eq(1L), captor.capture());
        ConnectionRepository.ProviderRow cleared = captor.getValue();
        assertThat(cleared.encryptedApiKey()).isNull();
        assertThat(cleared.keyHint()).isEmpty();
        assertThat(cleared.verifiedAt()).isNull();
        assertThat(cleared.models()).isEmpty();
        assertThat(cleared.selectedModels()).isNull();
        verify(repository).upsertUserMeta(eq(1L), eq("active_provider_id"), any());
    }

    @Test
    void saveProviderValidatesPersistsAndPreservesThinkingDialectAndMode() {
        ConnectionRepository.ProviderRow existingCustom = new ConnectionRepository.ProviderRow(
                "custom-bailian",
                "阿里云百炼",
                true,
                false,
                "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                "",
                List.of("qwen4-max"),
                List.of("qwen4-max"),
                "enc-key",
                "sk-***9999",
                "2026-12-19T00:00:00Z",
                PresetProviders.THINKING_DEFAULT,
                PresetProviders.DIALECT_NONE
        );
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                "active_provider_id", "custom-bailian",
                "active_model", "qwen4-max"
        ));
        when(repository.listUserProviders(1L)).thenReturn(List.of(existingCustom));

        // Invalid thinkingMode rejected with 400
        org.assertj.core.api.Assertions.assertThatThrownBy(() ->
                service.saveProvider(1L, Map.of(
                        "id", "custom-bailian",
                        "baseUrl", "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                        "syncModels", false,
                        "thinkingMode", "off_enable_thinking"
                ))
        ).isInstanceOf(com.ordo.common.ApiException.class);

        // Invalid thinkingDialect rejected with 400
        org.assertj.core.api.Assertions.assertThatThrownBy(() ->
                service.saveProvider(1L, Map.of(
                        "id", "custom-bailian",
                        "baseUrl", "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                        "syncModels", false,
                        "thinkingDialect", "invalid_dialect"
                ))
        ).isInstanceOf(com.ordo.common.ApiException.class);

        // Valid thinkingMode + thinkingDialect saved
        service.saveProvider(1L, Map.of(
                "id", "custom-bailian",
                "baseUrl", "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                "syncModels", false,
                "thinkingMode", PresetProviders.THINKING_OFF,
                "thinkingDialect", PresetProviders.DIALECT_DASHSCOPE
        ));
        ArgumentCaptor<ConnectionRepository.ProviderRow> captor = ArgumentCaptor.forClass(ConnectionRepository.ProviderRow.class);
        verify(repository).upsertProvider(eq(1L), captor.capture());
        assertThat(captor.getValue().thinkingMode()).isEqualTo(PresetProviders.THINKING_OFF);
        assertThat(captor.getValue().thinkingDialect()).isEqualTo(PresetProviders.DIALECT_DASHSCOPE);

        assertThat(PresetProviders.defaultThinkingModeForPreset("DeepSeek")).isEqualTo(PresetProviders.THINKING_DEFAULT);
        assertThat(PresetProviders.defaultThinkingModeForPreset("Qwen")).isEqualTo(PresetProviders.THINKING_DEFAULT);
        assertThat(PresetProviders.defaultThinkingModeForPreset("OpenAI")).isEqualTo(PresetProviders.THINKING_DEFAULT);

        assertThat(PresetProviders.defaultThinkingDialectForPreset("Qwen")).isEqualTo(PresetProviders.DIALECT_DASHSCOPE);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("DeepSeek")).isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("MiMo")).isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("Zhipu")).isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("Doubao")).isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("OpenAI")).isEqualTo(PresetProviders.DIALECT_OPENAI_EFFORT);
        assertThat(PresetProviders.defaultThinkingDialectForPreset("Custom")).isEqualTo(PresetProviders.DIALECT_NONE);

        // baseUrl inference for custom providers (including Bailian workspace maas domain)
        assertThat(PresetProviders.inferThinkingDialect("custom-bailian", "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"))
                .isEqualTo(PresetProviders.DIALECT_DASHSCOPE);
        assertThat(PresetProviders.inferThinkingDialect("custom-bailian", "https://dashscope.aliyuncs.com/compatible-mode/v1"))
                .isEqualTo(PresetProviders.DIALECT_DASHSCOPE);
        assertThat(PresetProviders.inferThinkingDialect("custom-bailian", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"))
                .isEqualTo(PresetProviders.DIALECT_DASHSCOPE);
        assertThat(PresetProviders.inferThinkingDialect("custom-ds", "https://api.deepseek.com/v1"))
                .isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.inferThinkingDialect("custom-zhipu", "https://open.bigmodel.cn/api/paas/v4"))
                .isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.inferThinkingDialect("custom-doubao", "https://ark.cn-beijing.volces.com/api/v3"))
                .isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.inferThinkingDialect("custom-mimo", "https://api.xiaomimimo.com/v1"))
                .isEqualTo(PresetProviders.DIALECT_DEEPSEEK_OBJECT);
        assertThat(PresetProviders.inferThinkingDialect("custom-oa", "https://api.openai.com/v1"))
                .isEqualTo(PresetProviders.DIALECT_OPENAI_EFFORT);
        assertThat(PresetProviders.inferThinkingDialect("custom-evil", "https://evil.example.com/dashscope.aliyuncs.com/v1"))
                .isEqualTo(PresetProviders.DIALECT_NONE);

        // Saving custom Bailian with mode=off + dialect=none auto-infers dashscope
        service.saveProvider(1L, Map.of(
                "id", "custom-bailian",
                "baseUrl", "https://ws-abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                "syncModels", false,
                "thinkingMode", PresetProviders.THINKING_OFF,
                "thinkingDialect", PresetProviders.DIALECT_NONE
        ));
        verify(repository, org.mockito.Mockito.times(2)).upsertProvider(eq(1L), captor.capture());
        assertThat(captor.getValue().thinkingDialect()).isEqualTo(PresetProviders.DIALECT_DASHSCOPE);
    }

    @Test
    void saveProviderValidatesPersistsAndInfersApiProtocol() {
        ConnectionRepository.ProviderRow existingCustom = new ConnectionRepository.ProviderRow(
                "custom-codex", "Codex Relay", true, false,
                "https://relay.example.com/v1", "",
                List.of("gpt-5-codex"), null,
                "enc-key", "sk-12...34", "2026-04-01T00:00:00Z",
                PresetProviders.THINKING_DEFAULT,
                PresetProviders.DIALECT_NONE,
                PresetProviders.PROTOCOL_OPENAI_CHAT
        );
        when(repository.getUserMeta(1L)).thenReturn(Map.of(
                "active_provider_id", "custom-codex",
                "active_model", "gpt-5-codex"
        ));
        when(repository.listUserProviders(1L)).thenReturn(List.of(existingCustom));

        // Invalid apiProtocol rejected with 400
        org.assertj.core.api.Assertions.assertThatThrownBy(() ->
                service.saveProvider(1L, Map.of(
                        "id", "custom-codex",
                        "baseUrl", "https://relay.example.com/v1",
                        "syncModels", false,
                        "apiProtocol", "invalid_protocol"
                ))
        ).isInstanceOf(com.ordo.common.ApiException.class);

        // Explicit openai_responses persisted cleanly
        service.saveProvider(1L, Map.of(
                "id", "custom-codex",
                "baseUrl", "https://relay.example.com/v1",
                "syncModels", false,
                "apiProtocol", PresetProviders.PROTOCOL_OPENAI_RESPONSES
        ));
        ArgumentCaptor<ConnectionRepository.ProviderRow> captor = ArgumentCaptor.forClass(ConnectionRepository.ProviderRow.class);
        verify(repository).upsertProvider(eq(1L), captor.capture());
        assertThat(captor.getValue().apiProtocol()).isEqualTo(PresetProviders.PROTOCOL_OPENAI_RESPONSES);

        // Pasting /responses URL without explicit apiProtocol strips suffix and auto-infers openai_responses
        when(ssrfGuard.normalizeAndValidateBaseUrl("https://relay.example.com/v1/responses/", true))
                .thenReturn("https://relay.example.com/v1");
        service.saveProvider(1L, Map.of(
                "id", "custom-codex",
                "baseUrl", "https://relay.example.com/v1/responses/",
                "syncModels", false
        ));
        verify(repository, org.mockito.Mockito.times(2)).upsertProvider(eq(1L), captor.capture());
        assertThat(captor.getValue().baseUrl()).isEqualTo("https://relay.example.com/v1");
        assertThat(captor.getValue().apiProtocol()).isEqualTo(PresetProviders.PROTOCOL_OPENAI_RESPONSES);

        // Active LLM config and provider credential carry apiProtocol
        ConnectionRepository.ProviderRow savedResponses = new ConnectionRepository.ProviderRow(
                "custom-codex", "Codex Relay", true, false,
                "https://relay.example.com/v1", "",
                List.of("gpt-5-codex"), null,
                "enc-key", "sk-12...34", "2026-04-01T00:00:00Z",
                PresetProviders.THINKING_DEFAULT,
                PresetProviders.DIALECT_NONE,
                PresetProviders.PROTOCOL_OPENAI_RESPONSES
        );
        when(repository.listUserProviders(1L)).thenReturn(List.of(savedResponses));
        when(cryptoService.decryptSecret("enc-key", 1L, "custom-codex")).thenReturn("sk-plain");

        ConnectionService.ResolvedLlmConfig resolved = service.resolveActiveLlmConfig(1L);
        assertThat(resolved.apiProtocol()).isEqualTo(PresetProviders.PROTOCOL_OPENAI_RESPONSES);
        ConnectionService.ResolvedProviderCredential cred = service.resolveProviderCredential(1L, "custom-codex");
        assertThat(cred).isNotNull();
        assertThat(cred.apiProtocol()).isEqualTo(PresetProviders.PROTOCOL_OPENAI_RESPONSES);
    }
}
