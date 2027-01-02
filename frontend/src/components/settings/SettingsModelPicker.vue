<template>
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
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { NButton, NCheckbox, NInput, NPopover, NTag } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import { saveConnectionProvider } from '../../composables/useConnectionProviders.js';
import { isNonChatModel } from './providerDialect.js';

const props = defineProps({
  wb: { type: Object, required: true },
  currentProvider: { type: Object, required: true },
  baseUrl: { type: String, default: '' },
});

const emit = defineEmits(['error']);

const modelPopoverOpen = ref(false);
const modelSearchQuery = ref('');
const customModelInput = ref('');
const modelSelectionDirty = ref(false);
const savingModels = ref(false);
const modelSelectionHint = ref('');
const catalogModelsDraft = ref([]);
const selectedModelsDraft = ref(null);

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
    return (props.currentProvider.hasKey || props.currentProvider.noKeyNeeded)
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
    return (props.currentProvider.hasKey || props.currentProvider.noKeyNeeded)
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

function isModelActiveInWorkspace(modelId) {
  const data = props.wb.connectionData.value;
  return Boolean(data?.configured && data.providerId === props.currentProvider.id && data.model === modelId);
}

function syncFromProvider(provider, { force = true } = {}) {
  if (!provider) return;
  if (!force && modelSelectionDirty.value) return;
  catalogModelsDraft.value = Array.isArray(provider.models) ? [...provider.models] : [];
  selectedModelsDraft.value = Array.isArray(provider.selectedModels) ? [...provider.selectedModels] : null;
  modelSelectionDirty.value = false;
  modelSelectionHint.value = '';
}

watch(() => props.currentProvider, (next, prev) => {
  if (!next) return;
  const switchedProvider = !prev || prev.id !== next.id;
  syncFromProvider(next, { force: switchedProvider });
}, { immediate: true });

function toggleSelectAllModels(checked) {
  if (!catalogModelsDraft.value.length) return;
  selectedModelsDraft.value = checked ? [...catalogModelsDraft.value] : [];
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
}

function toggleSingleModel(modelId, checked) {
  const next = new Set(effectiveSelectedSet.value);
  if (checked) next.add(modelId);
  else next.delete(modelId);
  selectedModelsDraft.value = catalogModelsDraft.value.filter(m => next.has(m));
  modelSelectionDirty.value = true;
  modelSelectionHint.value = '';
}

function addCustomModelEntry() {
  const clean = customModelInput.value.trim();
  if (!clean) return;
  if (clean.length > 120 || /[\0\r\n]/.test(clean)) {
    emit('error', '模型 ID 长度须在 1 到 120 个字符内，且不能包含换行。');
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
  if (props.currentProvider.hasKey || props.currentProvider.noKeyNeeded) {
    void persistModelVisibility({
      silent: false,
      customToast: props.wb.l(`已删除模型 ${modelId}`, `Removed model ${modelId}`),
    });
  } else {
    props.wb.showToast(props.wb.l(`已从列表中移除 ${modelId}`, `Removed ${modelId}`));
  }
}

async function persistModelVisibility({ silent = false, customToast = '' } = {}) {
  const cur = props.currentProvider;
  if (!cur.hasKey && !cur.noKeyNeeded) return;
  if (!modelSelectionDirty.value || savingModels.value) return;
  savingModels.value = true;
  try {
    const res = await saveConnectionProvider(props.wb, {
      id: cur.id,
      name: cur.name,
      baseUrl: props.baseUrl.trim() || cur.baseUrl,
      custom: cur.custom,
      noKeyNeeded: cur.noKeyNeeded,
      syncModels: false,
      models: catalogModelsDraft.value,
      selectedModels: selectedModelsDraft.value,
    });
    await props.wb.loadConnectionStatus();
    const updatedProvider = res?.providers?.find(p => p.id === (res.savedProviderId || cur.id));
    if (updatedProvider) {
      syncFromProvider(updatedProvider, { force: true });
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
    emit('error', error?.message || props.wb.l('保存可见模型失败。', 'Failed to save models.'));
  } finally {
    savingModels.value = false;
  }
}

function onModelPopoverToggle(show) {
  if (show) {
    modelSearchQuery.value = '';
    return;
  }
  if (modelSelectionDirty.value && !props.wb.busy.value && (props.currentProvider.hasKey || props.currentProvider.noKeyNeeded)) {
    void persistModelVisibility({ silent: true });
  }
}

function closePopover(resetInputs = false) {
  modelPopoverOpen.value = false;
  if (resetInputs) {
    modelSearchQuery.value = '';
    customModelInput.value = '';
  }
}

function flushIfDirty() {
  if (modelSelectionDirty.value && !props.wb.busy.value && (props.currentProvider.hasKey || props.currentProvider.noKeyNeeded)) {
    void persistModelVisibility({ silent: true });
  }
}

function getPayloadFields(syncModels) {
  const fields = {};
  if (modelSelectionDirty.value || (!syncModels && catalogModelsDraft.value.length)) {
    fields.models = catalogModelsDraft.value;
  }
  if (selectedModelsDraft.value !== null) {
    fields.selectedModels = selectedModelsDraft.value;
  }
  return fields;
}

defineExpose({
  syncFromProvider,
  closePopover,
  flushIfDirty,
  getPayloadFields,
  isDirty: () => modelSelectionDirty.value,
  isOpen: () => modelPopoverOpen.value,
});
</script>

<style scoped>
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
