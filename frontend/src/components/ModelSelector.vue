<template>
  <n-select
    :id="id"
    :value="selectedValue"
    :options="groupedOptions"
    :size="size"
    filterable
    tag
    :disabled="disabled || wb.busy.value"
    :consistent-menu-width="false"
    :placeholder="placeholderText"
    class="workspace-model-select"
    @update:value="onSelectModel"
  >
    <template #empty>
      <div style="padding:8px 10px;text-align:center;">
        <p class="muted-label" style="margin:0 0 6px;">
          {{ hasReadyProvider
            ? wb.l('当前未勾选可见模型，请在设置勾选或直接输入模型 ID', 'No visible models selected. Enable models in Settings or type an ID.')
            : wb.l('尚未配置可用的模型渠道', 'No AI provider configured yet') }}
        </p>
        <n-button size="tiny" type="primary" secondary @click="wb.openSettings('ai')">
          {{ wb.l('去设置配置渠道', 'Configure Provider') }}
        </n-button>
      </div>
    </template>
    <template #action>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:2px 4px;">
        <n-button quaternary size="tiny" :disabled="wb.busy.value || !hasReadyProvider" @click="refreshModels">
          {{ wb.l('↻ 刷新模型列表', '↻ Refresh Models') }}
        </n-button>
        <n-button quaternary size="tiny" type="primary" @click="wb.openSettings('ai')">
          {{ wb.l('管理渠道...', 'Manage...') }}
        </n-button>
      </div>
    </template>
  </n-select>
</template>

<script setup>
import { computed } from 'vue';
import { NSelect, NButton } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
  size: { type: String, default: 'small' },
  disabled: { type: Boolean, default: false },
  id: { type: String, default: undefined },
});

const readyProviders = computed(() => {
  const list = props.wb.connectionData.value?.providers;
  return Array.isArray(list) ? list.filter(p => p.hasKey) : [];
});

const hasReadyProvider = computed(() => readyProviders.value.length > 0);

const activeProviderId = computed(() => {
  const data = props.wb.connectionData.value;
  if (data?.providerId && readyProviders.value.some(p => p.id === data.providerId)) {
    return data.providerId;
  }
  return readyProviders.value[0]?.id || null;
});

const selectedValue = computed(() => {
  const data = props.wb.connectionData.value;
  if (!hasReadyProvider.value || !activeProviderId.value || !data?.model) return null;
  return `${activeProviderId.value}::${data.model}`;
});

const placeholderText = computed(() => (
  hasReadyProvider.value
    ? props.wb.l('选择或输入模型 ID', 'Select or type model ID')
    : props.wb.l('去配置模型渠道', 'Configure AI provider')
));

const groupedOptions = computed(() => {
  return readyProviders.value.map(p => {
    const models = Array.isArray(p.visibleModels)
      ? p.visibleModels
      : (Array.isArray(p.selectedModels) ? p.selectedModels : (Array.isArray(p.models) ? p.models : []));
    const currentInThis = p.id === activeProviderId.value ? props.wb.connectionData.value?.model : null;
    const allowFallbackCurrent = !Array.isArray(p.selectedModels) && currentInThis && !models.includes(currentInThis);
    const merged = allowFallbackCurrent ? [currentInThis, ...models] : models;
    return {
      type: 'group',
      label: p.name,
      key: `group-${p.id}`,
      children: merged.map(m => ({
        label: `${p.name} · ${m}`,
        value: `${p.id}::${m}`,
      })),
    };
  }).filter(group => group.children.length > 0);
});

async function onSelectModel(rawValue) {
  if (typeof rawValue !== 'string' || !rawValue.trim()) return;
  let providerId = activeProviderId.value;
  let model = rawValue.trim();
  const sepIdx = model.indexOf('::');
  if (sepIdx > 0) {
    providerId = model.slice(0, sepIdx);
    model = model.slice(sepIdx + 2);
  }
  if (!providerId) {
    props.wb.openSettings('ai');
    return;
  }
  if (!model) return;
  await props.wb.selectActiveModel(providerId, model);
}

async function refreshModels() {
  if (!activeProviderId.value) return;
  await props.wb.syncProviderModels(activeProviderId.value);
}
</script>

<style scoped>
.workspace-model-select {
  width: 158px;
  min-width: 118px;
  max-width: 168px;
  flex: 0 1 158px;
}

@media (max-width: 480px) {
  .workspace-model-select {
    max-width: 100%;
    flex: 1 1 160px;
  }
}
</style>
