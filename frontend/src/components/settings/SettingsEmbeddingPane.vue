<template>
  <div id="settings-pane-embedding" style="display:flex;flex-direction:column;gap:16px;">
    <div class="ios-inset-panel" style="gap:8px;">
      <div class="ios-header-row" style="gap:8px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;">
          <strong id="embedding-active-summary" style="font-size:14px;">{{ activeSummaryText }}</strong>
          <n-tag
            v-if="indexStatusTag"
            id="embedding-index-status-tag"
            size="tiny"
            round
            :bordered="false"
            :type="indexStatusTag.type"
          >
            {{ indexStatusTag.text }}
          </n-tag>
        </div>
        <n-button
          id="refresh-embedding-status"
          size="small"
          secondary
          :loading="refreshing"
          :disabled="embeddingBusy || wb.busy.value"
          @click="refreshEmbeddingStatus(false)"
        >
          {{ wb.l('刷新状态', 'Refresh Status') }}
        </n-button>
      </div>

      <div class="ios-header-row" style="gap:8px;flex-wrap:wrap;">
        <p id="embedding-index-summary" class="muted-label" style="margin:0;">
          {{ indexSummaryLine }}
        </p>
        <n-button
          v-if="indexStats.totalSources > 0 && !reindexJob.running"
          id="embedding-manual-reindex-btn"
          size="tiny"
          secondary
          :loading="embeddingBusy && pendingAction === 'reindex'"
          :disabled="embeddingBusy || wb.busy.value || embeddingStatus.providerInvalid"
          @click="handleManualReindexClick"
        >
          {{ needsManualReindex ? wb.l('重建索引', 'Rebuild Index') : wb.l('全量重建索引', 'Rebuild All') }}
        </n-button>
      </div>

      <div v-if="reindexJob.running" id="embedding-reindex-progress" class="embedding-progress-box">
        <div class="ios-header-row" style="font-size:12.5px;">
          <span>
            {{ wb.l(
              `正在后台重建向量索引（${reindexJob.processed} / ${reindexJob.total}）`,
              `Reindexing knowledge base (${reindexJob.processed} / ${reindexJob.total})`,
            ) }}
          </span>
          <span class="muted-label">{{ reindexPercent }}%</span>
        </div>
        <n-progress
          type="line"
          :percentage="reindexPercent"
          :show-indicator="false"
          processing
          status="info"
        />
      </div>

      <div v-if="indexStats.failedSources > 0 && !reindexJob.running" id="embedding-failed-box" class="embedding-failed-box">
        <div class="ios-header-row" style="align-items:center;gap:8px;">
          <span style="font-size:12.5px;color:var(--err-text);font-weight:500;">
            {{ wb.l(
              `有 ${indexStats.failedSources} 篇资料向量索引失败（检索已自动走关键词兜底）`,
              `${indexStats.failedSources} source(s) failed indexing (BM25 fallback active)`,
            ) }}
          </span>
          <n-button
            id="embedding-retry-failed-btn"
            size="tiny"
            type="warning"
            secondary
            :loading="embeddingBusy && pendingAction === 'retry'"
            :disabled="embeddingBusy || wb.busy.value"
            @click="triggerReindex(true)"
          >
            {{ wb.l('重试失败项', 'Retry Failed') }}
          </n-button>
        </div>
        <ul v-if="failedItems.length" class="embedding-failed-list">
          <li v-for="item in failedItems" :key="item.id">
            <strong>{{ item.title || item.id }}</strong>：{{ item.error || wb.l('向量化失败', 'Indexing failed') }}
          </li>
        </ul>
      </div>
    </div>

    <n-alert
      v-if="embeddingStatus.providerInvalid"
      id="embedding-invalid-alert"
      type="warning"
      :title="wb.l('当前向量化渠道已失效', 'Embedding provider unavailable')"
    >
      <div style="display:flex;flex-direction:column;gap:8px;">
        <span>{{ embeddingStatus.warning }}</span>
        <div>
          <n-button
            id="embedding-fallback-builtin-btn"
            size="tiny"
            type="primary"
            secondary
            :loading="embeddingBusy && pendingAction === 'fallback'"
            :disabled="embeddingBusy || wb.busy.value"
            @click="switchBackToBuiltin"
          >
            {{ wb.l('一键切回内置免费模型', 'Switch Back to Built-in Model') }}
          </n-button>
        </div>
      </div>
    </n-alert>

    <form id="embedding-config-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="saveEmbedding(false)">
      <div>
        <label class="embedding-field-label">{{ wb.l('向量化方式', 'Embedding Engine') }}</label>
        <n-radio-group
          id="embedding-mode-group"
          v-model:value="form.mode"
          :disabled="embeddingBusy || wb.busy.value"
          @update:value="onModeChange"
        >
          <n-radio-button value="builtin">
            {{ wb.l('内置免费 (bge-small-zh-v1.5)', 'Built-in Free') }}
          </n-radio-button>
          <n-radio-button value="custom">
            {{ wb.l('外部 API 渠道', 'Custom API') }}
          </n-radio-button>
        </n-radio-group>
      </div>

      <div v-if="form.mode === 'builtin'" class="ios-inset-panel" style="gap:4px;">
        <strong style="font-size:13px;">{{ embeddingStatus.builtinModel || 'BAAI/bge-small-zh-v1.5' }}</strong>
        <p class="muted-label" style="margin:0;">
          {{ wb.l('本机 ONNX 推理 · 固定 512 维（HNSW 加速）· 零外部 API 费用', 'Local ONNX · fixed 512d (HNSW accelerated) · zero API cost') }}
        </p>
      </div>

      <template v-else>
        <div>
          <div class="ios-header-row" style="margin-bottom:6px;">
            <label for="embedding-provider-select" class="embedding-field-label" style="margin-bottom:0;">
              {{ wb.l('供应商渠道', 'Provider') }}
            </label>
            <button
              id="go-manage-providers-btn"
              type="button"
              class="inline-text-btn"
              @click="wb.openSettings('ai')"
            >
              {{ wb.l('前往「模型与连接」管理渠道', 'Manage providers in Models & API') }}
            </button>
          </div>
          <n-select
            id="embedding-provider-select"
            v-model:value="form.providerId"
            :options="readyProviderOptions"
            :placeholder="readyProviderOptions.length
              ? wb.l('选择已配置密钥的渠道', 'Select a configured provider')
              : wb.l('暂无已验证渠道，请先在「模型与连接」配置密钥', 'No verified providers yet')"
            :disabled="embeddingBusy || wb.busy.value || !readyProviderOptions.length"
            @update:value="onEmbeddingProviderChange"
          />
        </div>

        <div>
          <label for="embedding-model-select" class="embedding-field-label">
            {{ wb.l('嵌入模型 ID', 'Embedding Model ID') }}
          </label>
          <n-select
            id="embedding-model-select"
            v-model:value="form.model"
            filterable
            tag
            clearable
            :options="candidateModelOptions"
            :placeholder="wb.l('选择推荐模型，或直接输入模型 ID 按回车', 'Pick a model or type a custom ID and press Enter')"
            :disabled="embeddingBusy || wb.busy.value || !form.providerId"
            @update:value="onModelSelectChange"
          />
        </div>

        <div>
          <label for="embedding-dim-select" class="embedding-field-label">
            {{ wb.l('向量维度', 'Vector Dimension') }}
          </label>
          <div class="embedding-dim-row">
            <n-select
              id="embedding-dim-select"
              v-model:value="form.dimPreset"
              :options="dimensionPresetOptions"
              :disabled="embeddingBusy || wb.busy.value || !form.providerId"
              style="flex:1;min-width:220px;"
              @update:value="onDimPresetChange"
            />
            <n-input-number
              v-if="form.dimPreset === 'custom'"
              id="embedding-custom-dim-input"
              v-model:value="form.customDim"
              :min="64"
              :max="4096"
              :step="64"
              :placeholder="wb.l('64–4096', '64–4096')"
              :disabled="embeddingBusy || wb.busy.value"
              style="width:140px;"
              @update:value="markDirty"
            />
          </div>
        </div>
      </template>

      <div class="ios-header-row" style="justify-content:flex-end;gap:8px;flex-wrap:wrap;">
        <n-button id="cancel-embedding-btn" quaternary @click="wb.closeSettings()">
          {{ wb.l('关闭', 'Close') }}
        </n-button>
        <n-button
          v-if="form.mode === 'custom'"
          id="embedding-probe-btn"
          secondary
          :loading="embeddingBusy && pendingAction === 'probe'"
          :disabled="embeddingBusy || wb.busy.value || !canSubmitCustom"
          @click="probeEmbedding"
        >
          {{ wb.l('测试连通性', 'Test Connection') }}
        </n-button>
        <n-button
          id="embedding-save-btn"
          attr-type="submit"
          type="primary"
          :loading="embeddingBusy && pendingAction === 'save'"
          :disabled="embeddingBusy || wb.busy.value || (form.mode === 'custom' && !canSubmitCustom)"
        >
          {{ wb.l('应用向量化模型', 'Apply Embedding Model') }}
        </n-button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { NAlert, NButton, NInputNumber, NProgress, NRadioButton, NRadioGroup, NSelect, NTag } from 'naive-ui';
import { useEmbeddingSettings } from '../../composables/useEmbeddingSettings.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const {
  form,
  refreshing,
  embeddingBusy,
  pendingAction,
  embeddingStatus,
  readyProviderOptions,
  indexStats,
  reindexJob,
  failedItems,
  candidateModelOptions,
  dimensionPresetOptions,
  canSubmitCustom,
  activeSummaryText,
  indexSummaryLine,
  reindexPercent,
  needsManualReindex,
  indexStatusTag,
  markDirty,
  onModeChange,
  onEmbeddingProviderChange,
  onModelSelectChange,
  onDimPresetChange,
  refreshEmbeddingStatus,
  probeEmbedding,
  saveEmbedding,
  switchBackToBuiltin,
  handleManualReindexClick,
  triggerReindex,
} = useEmbeddingSettings(props.wb);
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

.embedding-field-label {
  display: block;
  font-size: 13.5px;
  font-weight: 500;
  margin-bottom: 6px;
}

.embedding-dim-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.embedding-progress-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
}

.embedding-failed-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--err-bg);
  border: 1px solid var(--err-border, transparent);
}

.embedding-failed-list {
  margin: 0;
  padding-left: 16px;
  font-size: 12px;
  color: var(--text-secondary);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
</style>
