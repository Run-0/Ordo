<template>
  <div id="new-custom-provider-panel" style="display:flex;flex-direction:column;gap:14px;">
    <div class="ios-header-row">
      <strong style="font-size:14.5px;">{{ wb.l('添加渠道', 'Add Provider') }}</strong>
      <button
        id="cancel-add-custom-provider-btn"
        type="button"
        class="inline-text-btn"
        :disabled="wb.busy.value"
        @click="handleClose"
      >
        {{ wb.l('← 返回渠道列表', '← Back to Providers') }}
      </button>
    </div>

    <div v-if="deletedPresets.length" class="ios-inset-panel" style="gap:8px;">
      <strong style="font-size:13px;">{{ wb.l('重新添加预设渠道', 'Re-add Built-in Provider') }}</strong>
      <div style="display:flex;flex-wrap:wrap;gap:6px;">
        <n-button
          v-for="preset in deletedPresets"
          :key="preset.id"
          :data-restore-provider="preset.id"
          size="tiny"
          secondary
          :disabled="wb.busy.value"
          @click="restorePresetProvider(preset)"
        >
          + {{ preset.name }}
        </n-button>
      </div>
    </div>

    <div class="ios-inset-panel" style="gap:12px;">
      <strong style="font-size:13.5px;">{{ wb.l('新建自定义渠道', 'New Custom Provider') }}</strong>

      <div>
        <label for="custom-provider-name" style="display:block;font-size:13px;font-weight:500;margin-bottom:5px;">
          {{ wb.l('渠道名称', 'Provider Name') }}
        </label>
        <n-input
          v-model:value="customForm.name"
          :placeholder="wb.l('渠道名称', 'Provider name')"
          :input-props="{ id: 'custom-provider-name', maxlength: 40 }"
          :disabled="wb.busy.value"
        />
      </div>

      <div>
        <label for="custom-provider-url" style="display:block;font-size:13px;font-weight:500;margin-bottom:5px;">
          {{ wb.l('接口地址（Base URL）', 'Base URL') }}
        </label>
        <n-input
          v-model:value="customForm.baseUrl"
          placeholder="https://api.example.com/v1"
          :input-props="{ id: 'custom-provider-url', maxlength: 250 }"
          :disabled="wb.busy.value"
          @update:value="onCustomBaseUrlInput"
        />
      </div>

      <div>
        <label for="custom-provider-protocol" style="display:block;font-size:13px;font-weight:500;margin-bottom:5px;">
          {{ wb.l('接口协议', 'API Protocol') }}
        </label>
        <n-select
          id="custom-provider-protocol"
          v-model:value="customForm.apiProtocol"
          :options="API_PROTOCOL_OPTIONS"
          :disabled="wb.busy.value"
          @update:value="onCustomApiProtocolChange"
        />
      </div>

      <div>
        <label for="custom-provider-key" style="display:block;font-size:13px;font-weight:500;margin-bottom:5px;">
          {{ wb.l('API Key（可选）', 'API Key (Optional)') }}
        </label>
        <n-input
          v-model:value="customForm.apiKey"
          :type="showCustomApiKey ? 'text' : 'password'"
          :placeholder="wb.l('输入 API Key', 'Enter API Key')"
          :input-props="{ id: 'custom-provider-key', maxlength: 250, autocomplete: 'new-password' }"
          :disabled="wb.busy.value"
        >
          <template #suffix>
            <button
              id="toggle-custom-key-visibility"
              class="icon-btn"
              type="button"
              style="width:26px;height:26px;"
              aria-label="显示或隐藏 API Key"
              @click="showCustomApiKey = !showCustomApiKey"
            >
              <AppIcon :name="showCustomApiKey ? 'eye-off' : 'eye'" />
            </button>
          </template>
        </n-input>
      </div>
    </div>

    <div class="ios-header-row" style="justify-content:flex-end;gap:8px;flex-wrap:wrap;">
      <n-button size="small" quaternary :disabled="wb.busy.value" @click="handleClose">
        {{ wb.l('取消', 'Cancel') }}
      </n-button>
      <n-button
        v-if="customForm.apiKey.trim()"
        id="confirm-custom-provider-test-btn"
        size="small"
        secondary
        :loading="wb.busy.value && pendingAction === 'custom-test'"
        :disabled="wb.busy.value"
        @click="submitCreate(true)"
      >
        {{ wb.l('创建并测试连通', 'Create & Test') }}
      </n-button>
      <n-button
        id="confirm-custom-provider-btn"
        attr-type="submit"
        size="small"
        type="primary"
        :loading="wb.busy.value && pendingAction === 'custom-save'"
        :disabled="wb.busy.value"
      >
        {{ customForm.apiKey.trim() ? wb.l('创建并保存', 'Create & Save') : wb.l('创建并选中', 'Create & Select') }}
      </n-button>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue';
import { NButton, NInput, NSelect } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import { API_PROTOCOL_OPTIONS, RESPONSES_SUFFIX_RE } from './providerDialect.js';

const props = defineProps({
  wb: { type: Object, required: true },
  deletedPresets: { type: Array, default: () => [] },
});

const emit = defineEmits(['close', 'created', 'restored', 'error']);

const customForm = reactive({ name: '', baseUrl: '', apiProtocol: 'openai_chat', apiKey: '' });
const showCustomApiKey = ref(false);
const pendingAction = ref('');
const localError = ref('');

function resetForm() {
  customForm.name = '';
  customForm.baseUrl = '';
  customForm.apiProtocol = 'openai_chat';
  customForm.apiKey = '';
  showCustomApiKey.value = false;
  pendingAction.value = '';
}

function handleClose() {
  resetForm();
  emit('close');
}

function onCustomBaseUrlInput(nextVal) {
  const raw = String(nextVal || '').trim();
  if (RESPONSES_SUFFIX_RE.test(raw)) {
    customForm.baseUrl = raw.replace(RESPONSES_SUFFIX_RE, '');
    customForm.apiProtocol = 'openai_responses';
  }
}

function onCustomApiProtocolChange(nextProtocol) {
  customForm.apiProtocol = nextProtocol || 'openai_chat';
}

function submitCreate(syncModels = false) {
  const withKey = Boolean(customForm.apiKey.trim());
  const effectiveSync = Boolean(syncModels && withKey);
  pendingAction.value = effectiveSync ? 'custom-test' : 'custom-save';
  localError.value = '';
  emit('error', '');
  props.wb.runAction(localError, async () => {
    const startedAt = performance.now();
    try {
      const name = customForm.name.trim();
      const baseUrl = customForm.baseUrl.trim();
      const apiKey = customForm.apiKey.trim();
      if (!name || !baseUrl) throw new Error('请填写自定义渠道名称和接口地址。');
      const payload = {
        name,
        baseUrl,
        apiProtocol: customForm.apiProtocol || 'openai_chat',
        custom: true,
        noKeyNeeded: false,
        syncModels: effectiveSync,
      };
      if (apiKey) payload.apiKey = apiKey;

      const res = await props.wb.request('/api/connection/provider', {
        method: 'POST',
        body: payload,
      });
      const elapsedMs = Math.max(1, Math.round(performance.now() - startedAt));
      resetForm();
      await props.wb.loadConnectionStatus();
      props.wb.loadRemoteBalance();
      emit('created', res?.savedProviderId || '');

      const count = Array.isArray(res?.observedModelIds) ? res.observedModelIds.length : 0;
      if (res?.syncWarning) {
        props.wb.notify({
          type: 'warning',
          title: `渠道「${name}」已创建并保存（${elapsedMs}ms），但未拉取到模型列表`,
          content: res.syncWarning,
        });
      } else if (effectiveSync && count > 0) {
        props.wb.notify({
          type: 'success',
          title: `渠道「${name}」创建并连通成功（${elapsedMs}ms）`,
          content: `已从接口同步 ${count} 个模型，可在下方工作区模型选择器中筛选使用。`,
        });
      } else if (apiKey) {
        props.wb.notify({
          type: 'success',
          title: `渠道「${name}」已创建并保存密钥（${elapsedMs}ms）`,
          content: '可点击「测试连通并同步模型」拉取模型，或在下方模型选择器手动添加模型 ID。',
        });
      } else {
        props.wb.showToast(`已新建渠道「${name}」，请继续填写 API Key`);
      }
    } catch (error) {
      props.wb.notify({
        type: 'error',
        title: effectiveSync ? '创建并连通测试失败' : '新建自定义渠道失败',
        content: error?.message || '请检查渠道名称、接口地址与 API Key 后重试。',
      });
    } finally {
      pendingAction.value = '';
    }
  });
}

async function restorePresetProvider(preset) {
  props.wb.runAction(localError, async () => {
    await props.wb.request('/api/connection/provider/delete', {
      method: 'POST',
      body: { id: preset.id, action: 'restore' },
    });
    resetForm();
    await props.wb.loadConnectionStatus();
    emit('restored', preset.id);
    props.wb.showToast(props.wb.l(
      `已重新添加「${preset.name}」，请填写 API Key`,
      `Re-added "${preset.name}". Enter an API key to use it.`,
    ));
  });
}

defineExpose({ resetForm, submitCreate });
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
