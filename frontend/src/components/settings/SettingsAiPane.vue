<template>
  <div id="settings-pane-ai" style="display:flex;flex-direction:column;gap:16px;">
    <SettingsBudgetGuardCard ref="budgetGuardRef" :wb="wb" />

    <form id="ai-key-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="onAiFormSubmit">
      <SettingsAddProviderView
        v-if="addingCustom"
        ref="addProviderRef"
        :wb="wb"
        :deleted-presets="deletedPresets"
        @close="closeAddingCustom"
        @created="onCustomProviderCreated"
        @restored="onPresetProviderRestored"
        @error="msg => { aiError = msg; }"
      />

      <template v-else>
        <div>
          <div class="ios-header-row" style="margin-bottom:6px;">
            <label for="ai-provider-select" style="font-size:13.5px;font-weight:500;">{{ wb.l('供应商渠道', 'Provider') }}</label>
            <button
              id="add-custom-provider-btn"
              type="button"
              class="inline-text-btn"
              :disabled="wb.busy.value"
              @click="openAddingCustom"
            >
              {{ wb.l('+ 添加渠道', '+ Add Provider') }}
            </button>
          </div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <n-select
              id="ai-provider-select"
              v-model:value="selectedProviderId"
              :options="cleanProviderOptions"
              :disabled="wb.busy.value"
              style="flex:1;min-width:200px;"
              @update:value="onProviderChange"
            />
            <n-button
              v-if="providerList.length > 1"
              id="delete-provider-btn"
              size="small"
              quaternary
              type="error"
              :disabled="wb.busy.value"
              @click="removeCurrentProvider('delete')"
            >
              {{ wb.l('删除渠道', 'Delete') }}
            </n-button>
          </div>
        </div>

        <div>
          <label for="ai-baseurl-input" style="display:block;font-size:13.5px;font-weight:500;margin-bottom:6px;">{{ wb.l('接口地址（Base URL）', 'Base URL') }}</label>
          <n-input
            v-model:value="aiForm.baseUrl"
            placeholder="https://api.deepseek.com"
            :input-props="{ id: 'ai-baseurl-input', maxlength: 250 }"
            :disabled="wb.busy.value"
            @update:value="onBaseUrlInput"
          />
        </div>

        <div>
          <label for="ai-protocol-select" style="display:block;font-size:13.5px;font-weight:500;margin-bottom:6px;">{{ wb.l('接口协议', 'API Protocol') }}</label>
          <n-select
            id="ai-protocol-select"
            v-model:value="aiForm.apiProtocol"
            :options="API_PROTOCOL_OPTIONS"
            :disabled="wb.busy.value"
            @update:value="onApiProtocolChange"
          />
        </div>

        <div>
          <div class="ios-header-row" style="margin-bottom:6px;">
            <label for="ai-key-input" style="font-size:13.5px;font-weight:500;">API Key</label>
            <button
              v-if="currentProvider.hasKey && !currentProvider.noKeyNeeded"
              id="clear-provider-key-btn"
              type="button"
              class="inline-text-btn"
              :disabled="wb.busy.value"
              @click="removeCurrentProvider('clearKey')"
            >
              {{ wb.l('清除密钥', 'Clear Key') }}
            </button>
            <a
              v-else-if="currentProvider.keyLink"
              id="ai-key-link"
              class="muted-link"
              :href="currentProvider.keyLink"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ wb.l(`获取 ${currentProvider.name} API Key`, `Get ${currentProvider.name} API Key`) }}
            </a>
          </div>
          <n-input
            v-model:value="aiForm.apiKey"
            :type="showApiKey ? 'text' : 'password'"
            :placeholder="apiKeyPlaceholder"
            :input-props="{ id: 'ai-key-input', maxlength: 250, autocomplete: 'new-password' }"
            :disabled="wb.busy.value || Boolean(currentProvider.noKeyNeeded)"
          >
            <template #suffix>
              <button
                v-if="!currentProvider.noKeyNeeded"
                id="toggle-ai-key-visibility"
                class="icon-btn"
                type="button"
                style="width:26px;height:26px;"
                aria-label="显示或隐藏 API Key"
                @click="showApiKey = !showApiKey"
              >
                <AppIcon :name="showApiKey ? 'eye-off' : 'eye'" />
              </button>
            </template>
          </n-input>
        </div>

        <div>
          <div class="ios-header-row" style="margin-bottom:6px;">
            <label for="ai-thinking-mode-select" style="font-size:13.5px;font-weight:500;">
              {{ wb.l('深度思考控制', 'Thinking Mode Control') }}
            </label>
          </div>
          <n-select
            id="ai-thinking-mode-select"
            v-model:value="aiForm.thinkingMode"
            :options="thinkingModeOptions"
            :disabled="wb.busy.value"
            @update:value="onThinkingModeChange"
          />
          <div v-if="aiForm.thinkingMode !== 'default' && aiForm.apiProtocol !== 'openai_responses'" style="margin-top:8px;">
            <label for="ai-thinking-dialect-select" class="muted-label" style="display:block;font-size:12px;margin-bottom:4px;">
              {{ wb.l('协议方言', 'Protocol Dialect') }}
            </label>
            <n-select
              id="ai-thinking-dialect-select"
              v-model:value="aiForm.thinkingDialect"
              size="small"
              :options="thinkingDialectOptions"
              :disabled="wb.busy.value"
            />
            <p
              v-if="aiForm.thinkingDialect === 'none'"
              id="ai-thinking-dialect-warning"
              style="margin:6px 0 0;font-size:12px;line-height:1.5;color:#d97706;font-weight:500;"
            >
              {{ wb.l('未选择协议方言，开启/关闭思考不会生效。', 'Select a dialect for thinking control to take effect.') }}
            </p>
          </div>
        </div>

        <SettingsModelPicker
          ref="modelPickerRef"
          :wb="wb"
          :current-provider="currentProvider"
          :base-url="aiForm.baseUrl"
          @error="msg => { aiError = msg; }"
        />

        <div class="ios-header-row" style="justify-content:flex-end;gap:8px;flex-wrap:wrap;">
          <n-button id="cancel-ai-key-btn" quaternary @click="cancelAiKey">{{ wb.l('关闭', 'Close') }}</n-button>
          <n-button id="test-sync-provider-btn" secondary :loading="wb.busy.value && aiPendingAction === 'test'" :disabled="wb.busy.value" @click="testAndSyncProvider">
            {{ wb.l('测试连通并同步模型', 'Test & Sync Models') }}
          </n-button>
          <n-button id="save-ai-key-btn" attr-type="submit" type="primary" :loading="wb.busy.value && aiPendingAction === 'save'" :disabled="wb.busy.value">
            {{ wb.l('保存渠道设置', 'Save Provider') }}
          </n-button>
        </div>
      </template>
    </form>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { NButton, NInput, NSelect } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import SettingsAddProviderView from './SettingsAddProviderView.vue';
import SettingsBudgetGuardCard from './SettingsBudgetGuardCard.vue';
import SettingsModelPicker from './SettingsModelPicker.vue';
import {
  API_PROTOCOL_OPTIONS,
  RESPONSES_SUFFIX_RE,
  buildFallbackProviders,
  getThinkingDialectOptions,
  getThinkingModeOptions,
  inferThinkingDialect,
  resolveInitialThinkingDialect,
} from './providerDialect.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const fallbackProviders = buildFallbackProviders();
const selectedProviderId = ref('DeepSeek');
const aiForm = reactive({
  baseUrl: 'https://api.deepseek.com',
  apiKey: '',
  apiProtocol: 'openai_chat',
  thinkingMode: 'default',
  thinkingDialect: 'deepseek_object',
});

const budgetGuardRef = ref(null);
const addProviderRef = ref(null);
const modelPickerRef = ref(null);
const addingCustom = ref(false);
const showApiKey = ref(false);
const aiError = ref('');
const aiPendingAction = ref('');

const thinkingModeOptions = computed(() => getThinkingModeOptions(props.wb.l));
const thinkingDialectOptions = computed(() => getThinkingDialectOptions(props.wb.l));

const providerList = computed(() => {
  const fromServer = props.wb.connectionData.value?.providers;
  return Array.isArray(fromServer) && fromServer.length ? fromServer : fallbackProviders;
});

const deletedPresets = computed(() => {
  const list = props.wb.connectionData.value?.deletedPresets;
  return Array.isArray(list) ? list : [];
});

const cleanProviderOptions = computed(() => providerList.value.map(p => {
  if (!p.hasKey) return { label: p.name, value: p.id };
  const visibleLen = Array.isArray(p.visibleModels)
    ? p.visibleModels.length
    : (Array.isArray(p.models) ? p.models.length : 0);
  const suffix = visibleLen > 0 ? `已配密钥 · 工作区显示 ${visibleLen} 个` : '已配密钥 · 已隐藏工作区展示';
  return { label: `${p.name}（${suffix}）`, value: p.id };
}));

const currentProvider = computed(() => (
  providerList.value.find(p => p.id === selectedProviderId.value)
  || providerList.value[0]
  || fallbackProviders[0]
));

const apiKeyPlaceholder = computed(() => {
  if (currentProvider.value.noKeyNeeded) return props.wb.l('无需 API Key', 'No API key required');
  if (currentProvider.value.hasKey) return currentProvider.value.keyHint || props.wb.l('已保存密钥', 'Key saved');
  return props.wb.l('输入 API Key', 'Enter API Key');
});

function onThinkingModeChange(nextMode) {
  aiForm.thinkingMode = nextMode;
  if (nextMode !== 'default' && (!aiForm.thinkingDialect || aiForm.thinkingDialect === 'none')) {
    const inferred = inferThinkingDialect(currentProvider.value?.id, aiForm.baseUrl);
    if (inferred !== 'none') aiForm.thinkingDialect = inferred;
  }
}

function onBaseUrlInput(nextVal) {
  const raw = String(nextVal || '');
  if (RESPONSES_SUFFIX_RE.test(raw.trim())) {
    aiForm.baseUrl = raw.trim().replace(RESPONSES_SUFFIX_RE, '');
    aiForm.apiProtocol = 'openai_responses';
  }
}

function onApiProtocolChange(nextProtocol) {
  aiForm.apiProtocol = nextProtocol || 'openai_chat';
}

function syncAiFromStatus() {
  const data = props.wb.connectionData.value;
  const preferredId = data?.providerId || data?.provider || 'DeepSeek';
  const match = providerList.value.find(p => p.id === preferredId) || providerList.value[0];
  if (match) {
    selectedProviderId.value = match.id;
    aiForm.baseUrl = match.baseUrl || '';
    aiForm.apiProtocol = match.apiProtocol || 'openai_chat';
    aiForm.thinkingMode = match.thinkingMode || 'default';
    aiForm.thinkingDialect = resolveInitialThinkingDialect(match);
    modelPickerRef.value?.syncFromProvider(match, { force: true });
  }
  budgetGuardRef.value?.syncFromSummary(data?.usageSummary);
}

watch(() => props.wb.connectionData.value, data => {
  if (!data) return;
  if (props.wb.settingsOpen.value && !modelPickerRef.value?.isDirty()) {
    const match = providerList.value.find(p => p.id === selectedProviderId.value);
    if (match) modelPickerRef.value?.syncFromProvider(match, { force: false });
  }
});

watch(() => props.wb.settingsOpen.value, open => {
  if (open) {
    syncAiFromStatus();
    aiError.value = '';
    budgetGuardRef.value?.resetEditing();
    modelPickerRef.value?.closePopover(true);
    closeAddingCustom();
  } else {
    if (!props.wb.busy.value) {
      void budgetGuardRef.value?.flushIfDirty({ silentErrors: true });
    }
    modelPickerRef.value?.flushIfDirty();
    modelPickerRef.value?.closePopover(false);
  }
});

watch(() => props.wb.settingsTab.value, tab => {
  if (props.wb.settingsOpen.value && tab === 'ai') {
    budgetGuardRef.value?.syncFromSummary(props.wb.connectionData.value?.usageSummary);
    props.wb.loadRemoteBalance();
  } else if (modelPickerRef.value?.isOpen()) {
    modelPickerRef.value?.closePopover(false);
    modelPickerRef.value?.flushIfDirty();
  }
});

function onProviderChange(nextId) {
  selectedProviderId.value = nextId;
  const found = providerList.value.find(p => p.id === nextId);
  aiForm.baseUrl = found?.baseUrl || '';
  aiForm.apiKey = '';
  aiForm.apiProtocol = found?.apiProtocol || 'openai_chat';
  aiForm.thinkingMode = found?.thinkingMode || 'default';
  aiForm.thinkingDialect = resolveInitialThinkingDialect(found || { id: nextId, baseUrl: '' });
  modelPickerRef.value?.closePopover(true);
  modelPickerRef.value?.syncFromProvider(found, { force: true });
  aiError.value = '';
}

function submitProvider(syncModels = true, activate = false, mode = syncModels ? 'test' : 'save') {
  aiPendingAction.value = mode;
  aiError.value = '';
  props.wb.runAction(aiError, async () => {
    const startedAt = performance.now();
    try {
      await budgetGuardRef.value?.flushIfDirty({ silentErrors: false });
      const cur = currentProvider.value;
      const payload = {
        id: cur.id,
        name: cur.name,
        baseUrl: aiForm.baseUrl.trim(),
        apiKey: aiForm.apiKey.trim(),
        custom: cur.custom,
        noKeyNeeded: cur.noKeyNeeded,
        syncModels,
        activate,
        apiProtocol: aiForm.apiProtocol || 'openai_chat',
        thinkingMode: aiForm.thinkingMode || 'default',
        thinkingDialect: aiForm.thinkingDialect || inferThinkingDialect(cur.id, aiForm.baseUrl),
        ...(modelPickerRef.value?.getPayloadFields(syncModels) || {}),
      };
      const res = await props.wb.request('/api/connection/provider', {
        method: 'POST',
        body: payload,
      });
      const elapsedMs = Math.max(1, Math.round(performance.now() - startedAt));
      aiForm.apiKey = '';
      await props.wb.loadConnectionStatus();
      props.wb.loadRemoteBalance();
      const updatedProvider = res?.providers?.find(p => p.id === (res.savedProviderId || cur.id));
      if (updatedProvider) {
        aiForm.baseUrl = updatedProvider.baseUrl || aiForm.baseUrl;
        aiForm.apiProtocol = updatedProvider.apiProtocol || aiForm.apiProtocol || 'openai_chat';
        aiForm.thinkingMode = updatedProvider.thinkingMode || aiForm.thinkingMode || 'default';
        aiForm.thinkingDialect = updatedProvider.thinkingDialect || aiForm.thinkingDialect || inferThinkingDialect(cur.id, aiForm.baseUrl);
        modelPickerRef.value?.syncFromProvider(updatedProvider, { force: true });
      }

      const count = Array.isArray(res?.observedModelIds) ? res.observedModelIds.length : 0;
      const visibleCount = updatedProvider?.visibleModels?.length ?? updatedProvider?.models?.length ?? 0;
      const balanceNote = typeof res?.verifiedBalance === 'number'
        ? `（官网余额 ¥${Number(res.verifiedBalance).toFixed(2)}）` : '';

      if (res?.syncWarning) {
        props.wb.notify({
          type: 'warning',
          title: `渠道「${cur.name}」配置已保存（${elapsedMs}ms），但未拉取到模型列表`,
          content: res.syncWarning,
        });
      } else if (count > 0) {
        props.wb.notify({
          type: 'success',
          title: `连通测试成功（${elapsedMs}ms）· 「${cur.name}」已就绪`,
          content: `已从接口同步 ${count} 个模型${balanceNote}；当前工作区可见 ${visibleCount} 个模型（可在上方复选框筛选）。`,
        });
      } else {
        props.wb.notify({
          type: 'success',
          title: `「${cur.name}」配置已保存（${elapsedMs}ms）`,
          content: `凭据与接口配置已生效${balanceNote}，当前工作区可见 ${visibleCount} 个模型。`,
        });
      }
    } catch (error) {
      props.wb.notify({
        type: 'error',
        title: mode === 'test' ? '连通测试失败，未覆盖原有配置' : '保存渠道配置失败',
        content: error?.message || '请检查接口地址与 API Key 后重试。',
      });
    } finally {
      aiPendingAction.value = '';
    }
  });
}

function openAddingCustom() {
  modelPickerRef.value?.closePopover(false);
  aiError.value = '';
  addingCustom.value = true;
}

function closeAddingCustom() {
  addingCustom.value = false;
  addProviderRef.value?.resetForm();
}

function onCustomProviderCreated(savedProviderId) {
  addingCustom.value = false;
  if (savedProviderId) onProviderChange(savedProviderId);
}

function onPresetProviderRestored(presetId) {
  addingCustom.value = false;
  aiForm.apiKey = '';
  if (presetId) onProviderChange(presetId);
}

function onAiFormSubmit() {
  if (addingCustom.value) {
    addProviderRef.value?.submitCreate(false);
    return;
  }
  submitProvider(true, false, 'save');
}

function testAndSyncProvider() {
  submitProvider(true, false, 'test');
}

async function removeCurrentProvider(action) {
  const cur = currentProvider.value;
  const emb = props.wb.connectionData.value?.embedding;
  const usedByEmbedding = emb?.mode === 'custom' && emb?.providerId === cur.id;
  const embExtraZh = usedByEmbedding
    ? `注意：该渠道当前正用于文本向量化（${emb.model}），操作后外部向量化将暂停，可在「文本向量化」页面一键切回内置免费模型。` : '';
  const embExtraEn = usedByEmbedding
    ? ` Note: this provider is currently bound for text embeddings (${emb.model}); you can switch back to the built-in model in Text Embeddings.` : '';
  const ok = await props.wb.confirmAction(
    action === 'delete'
      ? {
          title: props.wb.l('删除供应商渠道', 'Delete Provider'),
          content: props.wb.l(
            `确定删除「${cur.name}」吗？该渠道及已保存的 API Key 将一并删除，后续重新添加需重新填写密钥。${embExtraZh}`,
            `Delete "${cur.name}"? Its saved API key will be permanently removed.${embExtraEn}`,
          ),
          positiveText: props.wb.l('确认删除', 'Delete'),
          type: 'error',
        }
      : {
          title: props.wb.l('清除渠道密钥', 'Clear API Key'),
          content: props.wb.l(
            `确定清除「${cur.name}」的 API Key 吗？${embExtraZh}`,
            `Clear saved API key for "${cur.name}"?${embExtraEn}`,
          ),
          positiveText: props.wb.l('确认清除', 'Clear'),
          type: 'error',
        },
  );
  if (!ok) return;
  props.wb.runAction(aiError, async () => {
    await props.wb.request('/api/connection/provider/delete', {
      method: 'POST',
      body: { id: cur.id, action },
    });
    aiForm.apiKey = '';
    await props.wb.loadConnectionStatus();
    props.wb.loadRemoteBalance();
    syncAiFromStatus();
    props.wb.showToast(action === 'delete'
      ? props.wb.l(`已删除「${cur.name}」及其密钥`, `Deleted "${cur.name}" and its key`)
      : props.wb.l(`已清除「${cur.name}」密钥`, `Cleared key for "${cur.name}"`));
  });
}

function cancelAiKey() {
  modelPickerRef.value?.flushIfDirty();
  modelPickerRef.value?.closePopover(false);
  aiForm.apiKey = '';
  aiError.value = '';
  props.wb.closeSettings();
}
</script>

<style scoped>
.inline-text-btn {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 12.5px;
  color: var(--accent);
  cursor: pointer;
}

.inline-text-btn:hover {
  text-decoration: underline;
}

.inline-text-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
</style>
