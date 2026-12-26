<template>
          <div id="settings-pane-ai" style="display:flex;flex-direction:column;gap:16px;">
            <div class="ios-inset-panel" style="gap:8px;">
              <div class="ios-header-row">
                <strong id="connection-message" style="font-size:14px;">{{ headerStatusText }}</strong>
                <n-button id="refresh-ai-status" size="small" secondary :disabled="wb.busy.value || Boolean(wb.aiConnection.loading)" @click="refreshAllAi">
                  {{ wb.l('刷新状态', 'Refresh Status') }}
                </n-button>
              </div>
              <p v-if="wb.remoteBalanceText.value" id="connection-remote-balance" class="muted-label">{{ wb.remoteBalanceText.value }}</p>
              <p id="connection-budget" class="muted-label">{{ budgetLine }}</p>
              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:4px;padding-top:10px;border-top:1px solid var(--divider);">
                <span style="font-size:12.5px;color:var(--text-secondary);font-weight:500;">{{ wb.l('每日防刷上限（元）', 'Daily Spend Cap (CNY)') }}</span>
                <n-input-number
                  id="daily-limit-input"
                  v-model:value="dailyLimitInput"
                  :min="0.5"
                  :max="1000"
                  :step="1"
                  size="small"
                  :placeholder="dailyUnlimited ? wb.l('不限制', 'Unlimited') : wb.l('输入上限', 'Limit')"
                  :disabled="wb.busy.value || dailyUnlimited"
                  style="width:118px;"
                  @focus="onGuardInputFocus"
                  @blur="onGuardInputBlur"
                  @keydown.enter.prevent="commitGuardInput()"
                />
                <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:12.5px;color:var(--text-secondary);">
                  <n-switch
                    id="daily-unlimited-switch"
                    v-model:value="dailyUnlimited"
                    size="small"
                    :disabled="wb.busy.value"
                    @update:value="onToggleUnlimited"
                  />
                  <span>{{ wb.l('不限制', 'Unlimited') }}</span>
                </label>
                <n-button
                  v-show="!dailyUnlimited"
                  id="save-guard-btn"
                  size="small"
                  secondary
                  :disabled="wb.busy.value"
                  @click="saveGuard()"
                >
                  {{ wb.l('应用', 'Apply') }}
                </n-button>
              </div>
            </div>

            <form id="ai-key-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="onAiFormSubmit">
              <div v-if="addingCustom" id="new-custom-provider-panel" style="display:flex;flex-direction:column;gap:14px;">
                <div class="ios-header-row">
                  <strong style="font-size:14.5px;">{{ wb.l('添加渠道', 'Add Provider') }}</strong>
                  <button
                    id="cancel-add-custom-provider-btn"
                    type="button"
                    class="inline-text-btn"
                    :disabled="wb.busy.value"
                    @click="closeAddingCustom"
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
                      :options="apiProtocolOptions"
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
                  <n-button size="small" quaternary :disabled="wb.busy.value" @click="closeAddingCustom">
                    {{ wb.l('取消', 'Cancel') }}
                  </n-button>
                  <n-button
                    v-if="customForm.apiKey.trim()"
                    id="confirm-custom-provider-test-btn"
                    size="small"
                    secondary
                    :loading="wb.busy.value && aiPendingAction === 'custom-test'"
                    :disabled="wb.busy.value"
                    @click="createCustomProvider(true)"
                  >
                    {{ wb.l('创建并测试连通', 'Create & Test') }}
                  </n-button>
                  <n-button
                    id="confirm-custom-provider-btn"
                    attr-type="submit"
                    size="small"
                    type="primary"
                    :loading="wb.busy.value && aiPendingAction === 'custom-save'"
                    :disabled="wb.busy.value"
                  >
                    {{ customForm.apiKey.trim() ? wb.l('创建并保存', 'Create & Save') : wb.l('创建并选中', 'Create & Select') }}
                  </n-button>
                </div>
              </div>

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
                  :options="apiProtocolOptions"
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

              <div>
                <div class="ios-header-row" style="margin-bottom:6px;">
                  <label for="model-visibility-trigger" style="font-size:13.5px;font-weight:500;">
                    {{ wb.l('选择出现在工作区的模型', 'Visible Workspace Models') }}
                  </label>
                  <span style="font-size:12px;color:var(--text-muted);">{{ modelCountLabel }}</span>
                </div>
                <n-popover
                  v-model:show="modelPopoverOpen"
                  trigger="click"
                  placement="top-start"
                  :flip="true"
                  :width="440"
                  :show-arrow="false"
                  @update:show="onModelPopoverToggle"
                >
                  <template #trigger>
                    <button
                      id="model-visibility-trigger"
                      type="button"
                      class="model-picker-trigger"
                      :disabled="wb.busy.value"
                    >
                      <span class="model-picker-trigger-text">{{ modelTriggerSummary }}</span>
                      <span class="model-picker-caret" aria-hidden="true">▾</span>
                    </button>
                  </template>
                  <div id="model-visibility-panel" class="model-picker-panel">
                    <div class="model-picker-toolbar">
                      <n-input
                        v-if="catalogModelsDraft.length > 5"
                        v-model:value="modelSearchQuery"
                        size="small"
                        clearable
                        :placeholder="wb.l('搜索模型名称...', 'Search models...')"
                        :input-props="{ id: 'model-visibility-search' }"
                      />
                      <div class="model-picker-all-row">
                        <n-checkbox
                          id="model-select-all-checkbox"
                          :checked="allModelsChecked"
                          :indeterminate="someModelsChecked"
                          :disabled="!catalogModelsDraft.length"
                          @update:checked="toggleSelectAllModels"
                        >
                          {{ wb.l('全选', 'Select all') }}
                        </n-checkbox>
                        <span class="muted-label" style="font-size:12px;">
                          {{ wb.l(`已选 ${checkedModelsList.length} / ${catalogModelsDraft.length}`, `${checkedModelsList.length} / ${catalogModelsDraft.length} selected`) }}
                        </span>
                      </div>
                    </div>

                    <div v-if="filteredCatalogModels.length" class="model-picker-list">
                      <div
                        v-for="modelId in filteredCatalogModels"
                        :key="modelId"
                        class="model-picker-item"
                      >
                        <n-checkbox
                          :checked="effectiveSelectedSet.has(modelId)"
                          style="flex:1;min-width:0;"
                          @update:checked="checked => toggleSingleModel(modelId, checked)"
                        >
                          <span class="model-picker-id">{{ modelId }}</span>
                        </n-checkbox>
                        <div class="model-picker-actions">
                          <n-tag
                            v-if="isModelActiveInWorkspace(modelId)"
                            size="tiny"
                            type="info"
                            round
                            :bordered="false"
                          >
                            {{ wb.l('当前使用', 'Active') }}
                          </n-tag>
                          <n-tag
                            v-else-if="isNonChatModel(modelId)"
                            size="tiny"
                            :bordered="false"
                          >
                            {{ wb.l('非对话模型', 'Non-chat') }}
                          </n-tag>
                          <button
                            type="button"
                            class="model-delete-btn"
                            :data-delete-model="modelId"
                            :title="wb.l(`删除模型：${modelId}`, `Remove model: ${modelId}`)"
                            :aria-label="wb.l(`删除模型：${modelId}`, `Remove model: ${modelId}`)"
                            :disabled="wb.busy.value || savingModels"
                            @click.stop="removeModelEntry(modelId)"
                          >
                            <AppIcon name="close" />
                          </button>
                        </div>
                      </div>
                    </div>
                    <p v-else class="muted-label" style="margin:8px 0;font-size:12.5px;">
                      {{ catalogModelsDraft.length
                        ? wb.l('没有匹配的模型名称。', 'No matching models.')
                        : (currentProvider.hasKey || currentProvider.noKeyNeeded
                          ? wb.l('暂无拉取到的模型，可先点击「测试连通并同步模型」或在下方手动添加。', 'No models yet. Test & Sync or add a model ID below.')
                          : wb.l('请先填写 API Key 并点击「测试连通并同步模型」实时拉取最新模型，也可在下方手动输入模型 ID 添加。', 'Enter an API key and click Test & Sync to fetch live models, or add a model ID below.')) }}
                    </p>

                    <div class="model-picker-custom-add">
                      <n-input
                        v-model:value="customModelInput"
                        size="small"
                        :placeholder="wb.l('输入模型 ID', 'Enter model ID')"
                        :input-props="{ id: 'custom-model-add-input', maxlength: 120 }"
                        @keydown.enter.prevent="addCustomModelEntry"
                      />
                      <n-button
                        id="add-custom-model-btn"
                        size="small"
                        secondary
                        :disabled="!customModelInput.trim()"
                        @click="addCustomModelEntry"
                      >
                        {{ wb.l('添加', 'Add') }}
                      </n-button>
                    </div>
                  </div>
                </n-popover>
                <p v-if="modelSelectionHint" class="muted-label" style="margin-top:4px;">{{ modelSelectionHint }}</p>
              </div>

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
import { reactive, ref, computed, watch } from 'vue';
import { NButton, NTag, NFormItem, NInput, NInputNumber, NSelect, NSwitch, NAlert, NCheckbox, NPopover } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import { PROVIDER_METAS } from '../../theme.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const isMultiTenant = computed(() => props.wb.auth?.mode === 'multi_tenant');
const statusView = computed(() => props.wb.connectionView.value || { reason: '', usageSummary: null });

const selectedProviderId = ref('DeepSeek');
function defaultThinkingDialectForPreset(id) {
  if (id === 'Qwen') return 'dashscope';
  if (id === 'DeepSeek' || id === 'MiMo' || id === 'Zhipu' || id === 'Doubao') return 'deepseek_object';
  if (id === 'OpenAI') return 'openai_effort';
  return 'none';
}

function matchesHostDomain(host, domain) {
  return host === domain || host.endsWith(`.${domain}`);
}

function inferThinkingDialect(id, baseUrl = '') {
  const byPreset = defaultThinkingDialectForPreset(id);
  if (byPreset !== 'none') return byPreset;
  const raw = String(baseUrl || '').trim();
  if (!raw) return 'none';
  let host = '';
  try {
    host = new URL(raw).hostname.toLowerCase();
  } catch {
    return 'none';
  }
  if (!host) return 'none';
  if (
    matchesHostDomain(host, 'dashscope.aliyuncs.com')
    || matchesHostDomain(host, 'dashscope-intl.aliyuncs.com')
    || matchesHostDomain(host, 'maas.aliyuncs.com')
  ) {
    return 'dashscope';
  }
  if (
    matchesHostDomain(host, 'api.deepseek.com')
    || host.endsWith('.deepseek.com')
    || matchesHostDomain(host, 'volces.com')
    || matchesHostDomain(host, 'bigmodel.cn')
    || matchesHostDomain(host, 'xiaomimimo.com')
  ) {
    return 'deepseek_object';
  }
  if (matchesHostDomain(host, 'api.openai.com')) {
    return 'openai_effort';
  }
  return 'none';
}

function resolveInitialThinkingDialect(provider) {
  const rawDialect = provider?.thinkingDialect || 'none';
  if (rawDialect !== 'none') return rawDialect;
  const inferred = inferThinkingDialect(provider?.id, provider?.baseUrl);
  return inferred !== 'none' ? inferred : 'none';
}

function onThinkingModeChange(nextMode) {
  aiForm.thinkingMode = nextMode;
  if (nextMode !== 'default' && (!aiForm.thinkingDialect || aiForm.thinkingDialect === 'none')) {
    const inferred = inferThinkingDialect(currentProvider.value?.id, aiForm.baseUrl);
    if (inferred !== 'none') {
      aiForm.thinkingDialect = inferred;
    }
  }
}

const aiForm = reactive({
  baseUrl: 'https://api.deepseek.com',
  apiKey: '',
  apiProtocol: 'openai_chat',
  thinkingMode: 'default',
  thinkingDialect: 'deepseek_object',
});

const apiProtocolOptions = computed(() => ([
  {
    label: 'Chat Completions (/chat/completions)',
    value: 'openai_chat',
  },
  {
    label: 'Responses API (/responses)',
    value: 'openai_responses',
  },
]));

const RESPONSES_SUFFIX_RE = /\/responses\/?$/i;

function onBaseUrlInput(nextVal) {
  const raw = String(nextVal || '');
  if (RESPONSES_SUFFIX_RE.test(raw.trim())) {
    aiForm.baseUrl = raw.trim().replace(RESPONSES_SUFFIX_RE, '');
    aiForm.apiProtocol = 'openai_responses';
  }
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

function onApiProtocolChange(nextProtocol) {
  aiForm.apiProtocol = nextProtocol || 'openai_chat';
}

const thinkingModeOptions = computed(() => ([
  {
    label: props.wb.l('跟随模型默认', 'Model default'),
    value: 'default',
  },
  {
    label: props.wb.l('关闭思考', 'Disable thinking'),
    value: 'off',
  },
  {
    label: props.wb.l('开启思考', 'Enable thinking'),
    value: 'on',
  },
]));

const thinkingDialectOptions = computed(() => ([
  {
    label: props.wb.l('百炼 / Qwen（enable_thinking）', 'Bailian / Qwen (enable_thinking)'),
    value: 'dashscope',
  },
  {
    label: props.wb.l('DeepSeek / MiMo / 智谱 / 豆包（thinking.type）', 'DeepSeek / MiMo / Zhipu / Doubao (thinking.type)'),
    value: 'deepseek_object',
  },
  {
    label: props.wb.l('OpenAI（reasoning_effort）', 'OpenAI (reasoning_effort)'),
    value: 'openai_effort',
  },
  {
    label: props.wb.l('不发送参数', 'None'),
    value: 'none',
  },
]));
const addingCustom = ref(false);
const customForm = reactive({ name: '', baseUrl: '', apiProtocol: 'openai_chat', apiKey: '' });
const showCustomApiKey = ref(false);
const showApiKey = ref(false);
const aiError = ref('');
const aiFeedback = ref(null);
const aiPendingAction = ref('');
const dailyLimitInput = ref(null);
const lastKnownLimit = ref(5);
const dailyUnlimited = ref(false);
const guardError = ref('');
const guardFeedback = ref('');
const guardEditing = ref(false);
let blurGuardTimer = null;

const modelPopoverOpen = ref(false);
const modelSearchQuery = ref('');
const customModelInput = ref('');
const modelSelectionDirty = ref(false);
const savingModels = ref(false);
const modelSelectionHint = ref('');
const catalogModelsDraft = ref([]);
const selectedModelsDraft = ref(null);

const fallbackProviders = Object.entries(PROVIDER_METAS).map(([id, meta]) => ({
  id,
  name: meta.name,
  custom: false,
  noKeyNeeded: Boolean(meta.noKeyNeeded),
  hasKey: false,
  keyHint: '',
  baseUrl: meta.baseUrl,
  keyLink: meta.keyLink || '',
  models: [],
  apiProtocol: 'openai_chat',
  thinkingMode: 'default',
  thinkingDialect: defaultThinkingDialectForPreset(id),
}));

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

const headerStatusText = computed(() => {
  const data = props.wb.connectionData.value;
  if (data?.configured) {
    return `当前使用：${data.providerName || data.provider} · ${data.model}`;
  }
  return statusView.value.reason;
});

const apiKeyPlaceholder = computed(() => {
  if (currentProvider.value.noKeyNeeded) return props.wb.l('无需 API Key', 'No API key required');
  if (currentProvider.value.hasKey) {
    return currentProvider.value.keyHint || props.wb.l('已保存密钥', 'Key saved');
  }
  return props.wb.l('输入 API Key', 'Enter API Key');
});

const budgetLine = computed(() => {
  const s = statusView.value.usageSummary;
  if (!s) return props.wb.aiConnection.loading ? props.wb.l('读取中…', 'Loading…') : '';
  return s.unlimited
    ? props.wb.l('每日防刷上限：不限制', 'Daily spend cap: Unlimited')
    : props.wb.l(`每日防刷上限：¥${Number(s.dailyLimitCny).toFixed(2)}/天`, `Daily spend cap: ¥${Number(s.dailyLimitCny).toFixed(2)}/day`);
});

const effectiveSelectedSet = computed(() => (
  selectedModelsDraft.value === null ? new Set(catalogModelsDraft.value) : new Set(selectedModelsDraft.value)
));

const checkedModelsList = computed(() => (
  catalogModelsDraft.value.filter(m => effectiveSelectedSet.value.has(m))
));

const allModelsChecked = computed(() => (
  catalogModelsDraft.value.length > 0 && checkedModelsList.value.length === catalogModelsDraft.value.length
));

const someModelsChecked = computed(() => (
  checkedModelsList.value.length > 0 && checkedModelsList.value.length < catalogModelsDraft.value.length
));

const filteredCatalogModels = computed(() => {
  const q = modelSearchQuery.value.trim().toLowerCase();
  if (!q) return catalogModelsDraft.value;
  return catalogModelsDraft.value.filter(m => m.toLowerCase().includes(q));
});

const modelCountLabel = computed(() => {
  if (!catalogModelsDraft.value.length) {
    return (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)
      ? props.wb.l('暂未拉取模型', 'No models synced')
      : props.wb.l('填 Key 后同步模型', 'Sync after adding key');
  }
  if (savingModels.value) return props.wb.l('正在保存模型选择…', 'Saving model selection…');
  return props.wb.l(
    `工作区显示 ${checkedModelsList.value.length} / ${catalogModelsDraft.value.length} 个`,
    `${checkedModelsList.value.length} / ${catalogModelsDraft.value.length} visible`,
  );
});

const modelTriggerSummary = computed(() => {
  if (!catalogModelsDraft.value.length) {
    return (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)
      ? props.wb.l('暂未拉取模型（点「测试连通并同步模型」拉取或点击手动添加）', 'No models yet (Test & Sync or add manually)')
      : props.wb.l('填写 API Key 后点「测试连通并同步模型」拉取最新模型，或点击手动添加', 'Add API key then Test & Sync, or click to add manually');
  }
  if (selectedModelsDraft.value === null || allModelsChecked.value) {
    return `全部 ${catalogModelsDraft.value.length} 个模型（点击勾选筛选）`;
  }
  if (!checkedModelsList.value.length) {
    return '未勾选模型（工作区下拉框暂隐藏此渠道）';
  }
  const preview = checkedModelsList.value.slice(0, 2).join('、');
  return checkedModelsList.value.length > 2
    ? `已选 ${checkedModelsList.value.length} 个：${preview}…`
    : `已选 ${checkedModelsList.value.length} 个：${preview}`;
});

const NON_CHAT_MODEL_RE = /(?:^|[-_.:/])(asr|tts|voiceclone|voicedesign|embedding|rerank|whisper|dall-e|moderation|realtime|audio|speech|video|image)(?:$|[-_.:/])/i;

function isNonChatModel(modelId) {
  return NON_CHAT_MODEL_RE.test(String(modelId || ''));
}

function isModelActiveInWorkspace(modelId) {
  const data = props.wb.connectionData.value;
  return Boolean(data?.configured && data.providerId === currentProvider.value.id && data.model === modelId);
}

function syncModelsDraftFromProvider(provider, { force = true } = {}) {
  if (!provider) return;
  if (!force && modelSelectionDirty.value) return;
  catalogModelsDraft.value = Array.isArray(provider.models) ? [...provider.models] : [];
  selectedModelsDraft.value = Array.isArray(provider.selectedModels) ? [...provider.selectedModels] : null;
  modelSelectionDirty.value = false;
  modelSelectionHint.value = '';
}

function syncGuardFromSummary(summary) {
  if (!summary) return;
  const rawLast = typeof summary.lastDailyLimitCny === 'number' && Number.isFinite(summary.lastDailyLimitCny) && summary.lastDailyLimitCny >= 0.5
    ? summary.lastDailyLimitCny
    : null;
  const currentLimit = typeof summary.dailyLimitCny === 'number' && Number.isFinite(summary.dailyLimitCny) && summary.dailyLimitCny >= 0.5
    ? summary.dailyLimitCny
    : null;
  if (rawLast !== null) {
    lastKnownLimit.value = rawLast;
  } else if (currentLimit !== null) {
    lastKnownLimit.value = currentLimit;
  }
  if (!guardEditing.value) {
    dailyUnlimited.value = Boolean(summary.unlimited);
    dailyLimitInput.value = summary.unlimited ? null : (currentLimit ?? lastKnownLimit.value);
  }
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
    syncModelsDraftFromProvider(match);
  }
  syncGuardFromSummary(data?.usageSummary);
}

watch(() => props.wb.connectionData.value, data => {
  if (!data) return;
  syncGuardFromSummary(data.usageSummary);
  if (props.wb.settingsOpen.value && !modelSelectionDirty.value) {
    const match = providerList.value.find(p => p.id === selectedProviderId.value);
    if (match) syncModelsDraftFromProvider(match, { force: false });
  }
});

watch(() => props.wb.settingsOpen.value, open => {
  if (open) {
    syncAiFromStatus();
    aiError.value = '';
    aiFeedback.value = null;
    guardError.value = '';
    guardFeedback.value = '';
    guardEditing.value = false;
    modelPopoverOpen.value = false;
    modelSearchQuery.value = '';
    customModelInput.value = '';
    closeAddingCustom();
  } else {
    if (blurGuardTimer) {
      window.clearTimeout(blurGuardTimer);
      blurGuardTimer = null;
    }
    if (isGuardInputDirty() && !props.wb.busy.value) {
      try {
        const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
        void persistGuardRequest(nextLimit, { showToast: false }).catch(() => {});
      } catch {
        // 弹窗已关闭时忽略无效未提交草稿数字
      }
    }
    if (modelSelectionDirty.value && !props.wb.busy.value && (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)) {
      void persistModelVisibility({ silent: true });
    }
    modelPopoverOpen.value = false;
  }
});

watch(() => props.wb.settingsTab.value, tab => {
  if (props.wb.settingsOpen.value && tab === 'ai') {
    syncGuardFromSummary(props.wb.connectionData.value?.usageSummary);
    props.wb.loadRemoteBalance();
  } else if (modelPopoverOpen.value) {
    modelPopoverOpen.value = false;
    if (modelSelectionDirty.value && !props.wb.busy.value && (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)) {
      void persistModelVisibility({ silent: true });
    }
  }
});

function clearAiFeedback() {
  aiError.value = '';
  aiFeedback.value = null;
}

function onProviderChange(nextId) {
  selectedProviderId.value = nextId;
  const found = providerList.value.find(p => p.id === nextId);
  aiForm.baseUrl = found?.baseUrl || '';
  aiForm.apiKey = '';
  aiForm.apiProtocol = found?.apiProtocol || 'openai_chat';
  aiForm.thinkingMode = found?.thinkingMode || 'default';
  aiForm.thinkingDialect = resolveInitialThinkingDialect(found || { id: nextId, baseUrl: '' });
  modelPopoverOpen.value = false;
  modelSearchQuery.value = '';
  customModelInput.value = '';
  syncModelsDraftFromProvider(found);
  clearAiFeedback();
}

function refreshAllAi() {
  if (props.wb.busy.value) return;
  props.wb.loadConnectionStatus();
  props.wb.loadRemoteBalance();
}

function parseValidDailyLimit(nextUnlimited) {
  if (nextUnlimited) return null;
  const numeric = Number(dailyLimitInput.value);
  if (dailyLimitInput.value === null || dailyLimitInput.value === '' || !Number.isFinite(numeric) || numeric < 0.5 || numeric > 1000) {
    throw new Error('每日防刷上限须为 0.5 到 1000 之间的数字。');
  }
  return Math.round(numeric * 100) / 100;
}

async function persistGuardRequest(nextLimit, { showToast = true } = {}) {
  guardError.value = '';
  await props.wb.request('/api/connection/guard', {
    method: 'POST',
    body: { dailyLimitCny: nextLimit },
  });
  await props.wb.loadConnectionStatus();
  if (nextLimit !== null) {
    lastKnownLimit.value = nextLimit;
    dailyLimitInput.value = nextLimit;
    guardFeedback.value = `已生效：每日上限 ¥${nextLimit.toFixed(2)}（重启后自动保留）`;
  } else {
    guardFeedback.value = '已生效：已关闭每日上限（仍保留单次防爆与并发锁）';
  }
  if (showToast) {
    props.wb.showToast(nextLimit === null ? '已关闭每日上限（仍保留单次防爆与并发锁）' : `已将每日防刷上限设为 ¥${nextLimit.toFixed(2)}`);
  }
}

function isGuardInputDirty() {
  if (dailyUnlimited.value) return false;
  const summary = props.wb.connectionData.value?.usageSummary;
  if (!summary || summary.unlimited) return true;
  if (dailyLimitInput.value === null || dailyLimitInput.value === '') return false;
  const rounded = Math.round(Number(dailyLimitInput.value) * 100) / 100;
  return Number.isFinite(rounded) && rounded !== Number(summary.dailyLimitCny);
}

function saveGuard(nextUnlimited = dailyUnlimited.value) {
  if (blurGuardTimer) {
    window.clearTimeout(blurGuardTimer);
    blurGuardTimer = null;
  }
  guardEditing.value = false;
  props.wb.runAction(guardError, async () => {
    const nextLimit = parseValidDailyLimit(nextUnlimited);
    await persistGuardRequest(nextLimit, { showToast: true });
  });
}

function commitGuardInput() {
  if (dailyUnlimited.value) return;
  saveGuard(false);
}

function onGuardInputFocus() {
  guardEditing.value = true;
  if (blurGuardTimer) {
    window.clearTimeout(blurGuardTimer);
    blurGuardTimer = null;
  }
}

function onGuardInputBlur() {
  guardEditing.value = false;
  if (blurGuardTimer) window.clearTimeout(blurGuardTimer);
  // 延迟片刻再保存，避免用户在改完数字后立刻点「保存渠道设置」或「应用」时因全局 busy 被吞点击。
  blurGuardTimer = window.setTimeout(async () => {
    blurGuardTimer = null;
    if (props.wb.busy.value || !isGuardInputDirty()) return;
    try {
      const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
      await persistGuardRequest(nextLimit, { showToast: false });
    } catch (error) {
      props.wb.notify({
        type: 'error',
        title: '保存每日防刷上限失败',
        content: error?.message || '',
      });
    }
  }, 160);
}

function onToggleUnlimited(checked) {
  if (blurGuardTimer) {
    window.clearTimeout(blurGuardTimer);
    blurGuardTimer = null;
  }
  guardEditing.value = false;
  dailyUnlimited.value = checked;
  if (!checked) {
    const summary = props.wb.connectionData.value?.usageSummary;
    const restored = (typeof summary?.lastDailyLimitCny === 'number' && summary.lastDailyLimitCny >= 0.5)
      ? summary.lastDailyLimitCny
      : (lastKnownLimit.value >= 0.5 ? lastKnownLimit.value : 5);
    dailyLimitInput.value = restored;
  } else {
    dailyLimitInput.value = null;
  }
  saveGuard(checked);
}

function toggleSelectAllModels(checked) {
  if (!catalogModelsDraft.value.length) return;
  selectedModelsDraft.value = checked ? [...catalogModelsDraft.value] : [];
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
}

function toggleSingleModel(modelId, checked) {
  const next = new Set(effectiveSelectedSet.value);
  if (checked) {
    next.add(modelId);
  } else {
    next.delete(modelId);
  }
  selectedModelsDraft.value = catalogModelsDraft.value.filter(m => next.has(m));
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
}

function addCustomModelEntry() {
  const clean = customModelInput.value.trim();
  if (!clean) return;
  if (clean.length > 120 || /[\0\r\n]/.test(clean)) {
    aiError.value = '模型 ID 长度须在 1 到 120 个字符内，且不能包含换行。';
    return;
  }
  if (!catalogModelsDraft.value.includes(clean)) {
    catalogModelsDraft.value = [...catalogModelsDraft.value, clean];
  }
  if (Array.isArray(selectedModelsDraft.value) && !selectedModelsDraft.value.includes(clean)) {
    selectedModelsDraft.value = [...selectedModelsDraft.value, clean];
  }
  customModelInput.value = '';
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
}

function removeModelEntry(modelId) {
  if (!modelId || savingModels.value || props.wb.busy.value) return;
  const nextCatalog = catalogModelsDraft.value.filter(m => m !== modelId);
  const nextSelected = selectedModelsDraft.value === null
    ? [...nextCatalog]
    : selectedModelsDraft.value.filter(m => m !== modelId && nextCatalog.includes(m));
  catalogModelsDraft.value = nextCatalog;
  selectedModelsDraft.value = nextSelected;
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
  if (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded) {
    void persistModelVisibility({
      silent: false,
      customToast: props.wb.l(`已删除模型 ${modelId}`, `Removed model ${modelId}`),
    });
  } else {
    props.wb.showToast(props.wb.l(`已从列表中移除 ${modelId}`, `Removed ${modelId}`));
  }
}

async function persistModelVisibility({ silent = false, customToast = '' } = {}) {
  const cur = currentProvider.value;
  if (!cur.hasKey && !cur.noKeyNeeded) return;
  if (!modelSelectionDirty.value || savingModels.value) return;
  savingModels.value = true;
  try {
    const res = await props.wb.request('/api/connection/provider', {
      method: 'POST',
      body: {
        id: cur.id,
        name: cur.name,
        baseUrl: aiForm.baseUrl.trim() || cur.baseUrl,
        custom: cur.custom,
        noKeyNeeded: cur.noKeyNeeded,
        syncModels: false,
        models: catalogModelsDraft.value,
        selectedModels: selectedModelsDraft.value,
      },
    });
    await props.wb.loadConnectionStatus();
    const updatedProvider = res?.providers?.find(p => p.id === (res.savedProviderId || cur.id));
    if (updatedProvider) {
      syncModelsDraftFromProvider(updatedProvider, { force: true });
    } else {
      modelSelectionDirty.value = false;
    }
    const visibleCount = updatedProvider?.visibleModels?.length ?? checkedModelsList.value.length;
    modelSelectionHint.value = props.wb.l(
      `已保存工作区可见模型（${visibleCount} / ${catalogModelsDraft.value.length} 个）`,
      `Saved visible models (${visibleCount} / ${catalogModelsDraft.value.length})`,
    );
    if (!silent) props.wb.showToast(customToast || modelSelectionHint.value);
  } catch (error) {
    aiError.value = error?.message || props.wb.l('保存可见模型失败。', 'Failed to save models.');
  } finally {
    savingModels.value = false;
  }
}

function onModelPopoverToggle(show) {
  if (show) {
    modelSearchQuery.value = '';
    return;
  }
  if (modelSelectionDirty.value && !props.wb.busy.value && (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)) {
    void persistModelVisibility({ silent: true });
  }
}

function submitProvider(syncModels = true, activate = false, mode = syncModels ? 'test' : 'save') {
  if (blurGuardTimer) {
    window.clearTimeout(blurGuardTimer);
    blurGuardTimer = null;
  }
  guardEditing.value = false;
  aiPendingAction.value = mode;
  clearAiFeedback();
  props.wb.runAction(aiError, async () => {
    const startedAt = performance.now();
    try {
      if (isGuardInputDirty()) {
        const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
        await persistGuardRequest(nextLimit, { showToast: false });
      }
      const cur = currentProvider.value;
      const apiKey = aiForm.apiKey.trim();
      const payload = {
        id: cur.id,
        name: cur.name,
        baseUrl: aiForm.baseUrl.trim(),
        apiKey,
        custom: cur.custom,
        noKeyNeeded: cur.noKeyNeeded,
        syncModels,
        activate,
        apiProtocol: aiForm.apiProtocol || 'openai_chat',
        thinkingMode: aiForm.thinkingMode || 'default',
        thinkingDialect: aiForm.thinkingDialect || inferThinkingDialect(cur.id, aiForm.baseUrl),
      };
      if (modelSelectionDirty.value || (!syncModels && catalogModelsDraft.value.length)) {
        payload.models = catalogModelsDraft.value;
      }
      if (selectedModelsDraft.value !== null) {
        payload.selectedModels = selectedModelsDraft.value;
      }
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
        syncModelsDraftFromProvider(updatedProvider, { force: true });
      }

      const count = Array.isArray(res?.observedModelIds) ? res.observedModelIds.length : 0;
      const visibleCount = updatedProvider?.visibleModels?.length ?? updatedProvider?.models?.length ?? 0;
      const balanceNote = typeof res?.verifiedBalance === 'number'
        ? `（官网余额 ¥${Number(res.verifiedBalance).toFixed(2)}）`
        : '';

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

function resetCustomForm() {
  customForm.name = '';
  customForm.baseUrl = '';
  customForm.apiProtocol = 'openai_chat';
  customForm.apiKey = '';
  showCustomApiKey.value = false;
}

function openAddingCustom() {
  resetCustomForm();
  modelPopoverOpen.value = false;
  clearAiFeedback();
  addingCustom.value = true;
}

function closeAddingCustom() {
  addingCustom.value = false;
  resetCustomForm();
}

function onAiFormSubmit() {
  if (addingCustom.value) {
    createCustomProvider(false);
    return;
  }
  submitProvider(true, false, 'save');
}

function testAndSyncProvider() {
  submitProvider(true, false, 'test');
}

function createCustomProvider(syncModels = false) {
  const withKey = Boolean(customForm.apiKey.trim());
  const effectiveSync = Boolean(syncModels && withKey);
  aiPendingAction.value = effectiveSync ? 'custom-test' : 'custom-save';
  clearAiFeedback();
  props.wb.runAction(aiError, async () => {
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
      if (apiKey) {
        payload.apiKey = apiKey;
      }
      const res = await props.wb.request('/api/connection/provider', {
        method: 'POST',
        body: payload,
      });
      const elapsedMs = Math.max(1, Math.round(performance.now() - startedAt));
      closeAddingCustom();
      await props.wb.loadConnectionStatus();
      props.wb.loadRemoteBalance();
      if (res?.savedProviderId) onProviderChange(res.savedProviderId);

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
      aiPendingAction.value = '';
    }
  });
}

async function restorePresetProvider(preset) {
  props.wb.runAction(aiError, async () => {
    await props.wb.request('/api/connection/provider/delete', {
      method: 'POST',
      body: { id: preset.id, action: 'restore' },
    });
    addingCustom.value = false;
    aiForm.apiKey = '';
    await props.wb.loadConnectionStatus();
    onProviderChange(preset.id);
    props.wb.showToast(props.wb.l(`已重新添加「${preset.name}」，请填写 API Key`, `Re-added "${preset.name}". Enter an API key to use it.`));
  });
}

async function removeCurrentProvider(action) {
  const cur = currentProvider.value;
  const emb = props.wb.connectionData.value?.embedding;
  const usedByEmbedding = emb?.mode === 'custom' && emb?.providerId === cur.id;
  const embExtraZh = usedByEmbedding
    ? `注意：该渠道当前正用于文本向量化（${emb.model}），操作后外部向量化将暂停，可在「文本向量化」页面一键切回内置免费模型。`
    : '';
  const embExtraEn = usedByEmbedding
    ? ` Note: this provider is currently bound for text embeddings (${emb.model}); you can switch back to the built-in model in Text Embeddings.`
    : '';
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
  if (modelSelectionDirty.value && (currentProvider.value.hasKey || currentProvider.value.noKeyNeeded)) {
    void persistModelVisibility({ silent: true });
  }
  modelPopoverOpen.value = false;
  aiForm.apiKey = '';
  clearAiFeedback();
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

.model-picker-trigger {
  width: 100%;
  min-height: 36px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 13.5px;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.model-picker-trigger:hover:not(:disabled) {
  border-color: var(--accent);
}

.model-picker-trigger:focus-visible {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-ring);
}

.model-picker-trigger:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.model-picker-trigger-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-picker-caret {
  color: var(--text-muted);
  flex-shrink: 0;
  font-size: 12px;
}

.model-picker-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: calc(100vw - 48px);
  max-height: min(320px, 60vh);
}

.model-picker-toolbar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--divider);
  flex-shrink: 0;
}

.model-picker-all-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 2px 4px;
}

.model-picker-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 170px;
  min-height: 0;
  overflow-y: auto;
  padding-right: 4px;
}

.model-picker-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  cursor: pointer;
}

.model-picker-item:hover {
  background: var(--bg-hover-subtle);
}

.model-picker-id {
  font-size: 13px;
  color: var(--text-primary);
  word-break: break-all;
}

.model-picker-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.model-delete-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-faint);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.model-delete-btn :deep(.nav-icon) {
  width: 13px;
  height: 13px;
}

.model-delete-btn:hover:not(:disabled) {
  background: var(--err-bg);
  color: var(--err-text);
}

.model-delete-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.model-picker-custom-add {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--divider);
  flex-shrink: 0;
}
</style>
