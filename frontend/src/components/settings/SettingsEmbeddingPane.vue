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
          @click="refreshEmbeddingStatus"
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
import { reactive, ref, computed, watch, onBeforeUnmount } from 'vue';
import { NAlert, NButton, NInputNumber, NProgress, NRadioButton, NRadioGroup, NSelect, NTag } from 'naive-ui';

const PRESET_DIMS = [256, 512, 1024, 1536, 2048];

const props = defineProps({
  wb: { type: Object, required: true },
});

const defaultStatus = () => ({
  mode: 'builtin',
  providerId: 'builtin',
  providerName: '内置免费模型',
  model: 'BAAI/bge-small-zh-v1.5',
  dimension: 512,
  requestedDimension: null,
  builtinModel: 'BAAI/bge-small-zh-v1.5',
  builtinDimension: 512,
  providerInvalid: false,
  warning: '',
  candidateModelsByProvider: {},
  indexStats: { totalSources: 0, syncedSources: 0, pendingSources: 0, failedSources: 0, staleSources: 0, failedItems: [] },
  reindexJob: { running: false, processed: 0, total: 0, succeeded: 0, failed: 0 },
});

const polledStatus = ref(null);
const refreshing = ref(false);
const embeddingBusy = ref(false);
const pendingAction = ref('');
const initialized = ref(false);
const formDirty = ref(false);

const form = reactive({
  mode: 'builtin',
  providerId: '',
  model: null,
  dimPreset: 'auto',
  customDim: 1024,
});
let pollTimer = null;

const embeddingStatus = computed(() => (
  polledStatus.value
  || props.wb.connectionData.value?.embedding
  || defaultStatus()
));

const providers = computed(() => {
  const list = props.wb.connectionData.value?.providers;
  return Array.isArray(list) ? list : [];
});

const readyProviders = computed(() => (
  providers.value.filter(p => p && (p.hasKey || p.noKeyNeeded))
));

const readyProviderOptions = computed(() => (
  readyProviders.value.map(p => ({ label: p.name, value: p.id }))
));

const indexStats = computed(() => embeddingStatus.value.indexStats || defaultStatus().indexStats);
const reindexJob = computed(() => embeddingStatus.value.reindexJob || defaultStatus().reindexJob);
const failedItems = computed(() => Array.isArray(indexStats.value.failedItems) ? indexStats.value.failedItems : []);

const candidateModels = computed(() => {
  if (!form.providerId) return [];
  const map = embeddingStatus.value.candidateModelsByProvider || {};
  const list = map[form.providerId];
  return Array.isArray(list) ? list : [];
});

const candidateModelOptions = computed(() => {
  const seen = new Set();
  const options = [];
  for (const id of candidateModels.value) {
    if (!id || seen.has(id)) continue;
    seen.add(id);
    options.push({ label: id, value: id });
  }
  const current = String(form.model || '').trim();
  if (current && !seen.has(current)) {
    options.unshift({ label: current, value: current });
  }
  return options;
});

const dimensionPresetOptions = computed(() => [
  { label: props.wb.l('默认（由模型自动决定）', 'Default (auto-detect)'), value: 'auto' },
  { label: props.wb.l('256 维', '256d'), value: '256' },
  { label: props.wb.l('512 维（HNSW 索引加速）', '512d (HNSW accelerated)'), value: '512' },
  { label: props.wb.l('1024 维（HNSW 索引加速）', '1024d (HNSW accelerated)'), value: '1024' },
  { label: props.wb.l('1536 维（HNSW 索引加速）', '1536d (HNSW accelerated)'), value: '1536' },
  { label: props.wb.l('2048 维', '2048d'), value: '2048' },
  { label: props.wb.l('自定义维度（64–4096）', 'Custom (64–4096)'), value: 'custom' },
]);

const effectiveRequestedDimension = computed(() => {
  if (form.mode !== 'custom' || form.dimPreset === 'auto') return null;
  if (form.dimPreset === 'custom') {
    const n = Number(form.customDim);
    return Number.isInteger(n) && n >= 64 && n <= 4096 ? n : null;
  }
  const n = Number(form.dimPreset);
  return Number.isInteger(n) && n >= 64 && n <= 4096 ? n : null;
});

const canSubmitCustom = computed(() => {
  if (!form.providerId || !String(form.model || '').trim()) return false;
  if (form.dimPreset === 'custom') {
    const n = Number(form.customDim);
    return Number.isInteger(n) && n >= 64 && n <= 4096;
  }
  return true;
});

const activeSummaryText = computed(() => {
  const s = embeddingStatus.value;
  const dimSuffix = s.dimension > 0 ? `（${s.dimension} 维）` : '';
  if (s.mode === 'custom') {
    return props.wb.l(
      `当前生效：${s.providerName || s.providerId} · ${s.model}${dimSuffix}`,
      `Active: ${s.providerName || s.providerId} · ${s.model}${dimSuffix}`,
    );
  }
  return props.wb.l(
    `当前生效：内置免费 · ${s.builtinModel || 'BAAI/bge-small-zh-v1.5'}${dimSuffix}`,
    `Active: Built-in · ${s.builtinModel || 'BAAI/bge-small-zh-v1.5'}${dimSuffix}`,
  );
});

const indexSummaryLine = computed(() => {
  const s = indexStats.value;
  if (!s.totalSources) {
    return props.wb.l('知识库暂无资料，导入资料后会自动使用当前模型生成向量索引。', 'No sources yet; imported sources will be indexed automatically.');
  }
  return props.wb.l(
    `知识库向量索引：已同步 ${s.syncedSources} / ${s.totalSources} 篇`,
    `Knowledge index: ${s.syncedSources} / ${s.totalSources} synced`,
  );
});

const reindexPercent = computed(() => {
  const total = Number(reindexJob.value.total || 0);
  const processed = Number(reindexJob.value.processed || 0);
  if (total <= 0) return 0;
  return Math.min(100, Math.round((processed / total) * 100));
});

const needsManualReindex = computed(() => {
  const s = indexStats.value;
  return (s.pendingSources || 0) > 0 || (s.staleSources || 0) > 0;
});

const indexStatusTag = computed(() => {
  if (reindexJob.value.running) {
    return {
      type: 'info',
      text: props.wb.l(`重建中 ${reindexJob.value.processed}/${reindexJob.value.total}`, `Reindexing ${reindexJob.value.processed}/${reindexJob.value.total}`),
    };
  }
  const s = indexStats.value;
  if (!s.totalSources) return null;
  if (s.failedSources > 0) {
    return { type: 'error', text: props.wb.l(`${s.failedSources} 篇失败`, `${s.failedSources} failed`) };
  }
  if ((s.pendingSources || 0) > 0 || (s.staleSources || 0) > 0) {
    return { type: 'warning', text: props.wb.l(`待同步 ${s.syncedSources}/${s.totalSources}`, `Pending ${s.syncedSources}/${s.totalSources}`) };
  }
  return { type: 'success', text: props.wb.l(`已同步 ${s.syncedSources}/${s.totalSources}`, `Synced ${s.syncedSources}/${s.totalSources}`) };
});

function syncFormFromStatus(st, force = false) {
  if (!force && initialized.value && formDirty.value) {
    return;
  }
  const s = st || embeddingStatus.value;
  form.mode = s.mode === 'custom' ? 'custom' : 'builtin';
  if (s.mode === 'custom') {
    form.providerId = s.providerId || readyProviders.value[0]?.id || '';
    form.model = s.model || null;
    const reqDim = Number(s.requestedDimension || 0);
    if (reqDim > 0) {
      if (PRESET_DIMS.includes(reqDim)) {
        form.dimPreset = String(reqDim);
      } else {
        form.dimPreset = 'custom';
        form.customDim = reqDim;
      }
    } else {
      form.dimPreset = 'auto';
    }
  } else {
    if (!form.providerId && readyProviders.value.length) {
      form.providerId = readyProviders.value[0].id;
    }
    form.dimPreset = 'auto';
  }
  initialized.value = true;
  if (force) {
    formDirty.value = false;
  }
}

watch(
  () => props.wb.connectionData.value?.embedding,
  (next) => {
    if (next) {
      polledStatus.value = next;
      syncFormFromStatus(next, false);
      managePolling(next);
    }
  },
  { immediate: true },
);

watch(
  () => props.wb.settingsTab.value,
  (tab) => {
    if (tab === 'embedding' && props.wb.settingsOpen.value) {
      void refreshEmbeddingStatus(true);
    }
  },
);

function markDirty() {
  formDirty.value = true;
}

function autoFillFirstCandidate(providerId) {
  const map = embeddingStatus.value.candidateModelsByProvider || {};
  const list = Array.isArray(map[providerId]) ? map[providerId] : [];
  if (list.length) {
    form.model = list[0];
  }
}

function onModeChange(nextMode) {
  formDirty.value = true;
  if (nextMode === 'custom') {
    if (!form.providerId || !readyProviders.value.some(p => p.id === form.providerId)) {
      form.providerId = readyProviders.value[0]?.id || '';
    }
    if (!String(form.model || '').trim() && form.providerId) {
      autoFillFirstCandidate(form.providerId);
    }
  }
}

function onEmbeddingProviderChange(nextId) {
  formDirty.value = true;
  form.model = null;
  form.dimPreset = 'auto';
  autoFillFirstCandidate(nextId);
}

function onModelSelectChange(val) {
  formDirty.value = true;
  form.model = val ? String(val).trim() : null;
}

function onDimPresetChange() {
  formDirty.value = true;
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function managePolling(statusObj) {
  const running = Boolean(statusObj?.reindexJob?.running);
  if (running && !pollTimer) {
    pollTimer = setInterval(async () => {
      try {
        const latest = await props.wb.request('/api/connection/embedding/status');
        if (latest) {
          polledStatus.value = latest;
          if (!latest.reindexJob?.running) {
            stopPolling();
            await props.wb.loadConnectionStatus();
          }
        }
      } catch {
        stopPolling();
      }
    }, 2000);
  } else if (!running && pollTimer) {
    stopPolling();
  }
}

onBeforeUnmount(stopPolling);

async function refreshEmbeddingStatus(silent = false) {
  if (!silent) refreshing.value = true;
  try {
    const latest = await props.wb.request('/api/connection/embedding/status');
    if (latest) {
      polledStatus.value = latest;
      syncFormFromStatus(latest, false);
      managePolling(latest);
    }
    if (!silent) {
      await props.wb.loadConnectionStatus();
    }
  } catch {
    // ignore silent refresh failure
  } finally {
    if (!silent) refreshing.value = false;
  }
}

function buildPayload(confirmReindex = false) {
  if (form.mode === 'builtin') {
    return confirmReindex ? { mode: 'builtin', confirmReindex: true } : { mode: 'builtin' };
  }
  const base = {
    mode: 'custom',
    providerId: form.providerId,
    model: String(form.model || '').trim(),
  };
  if (effectiveRequestedDimension.value !== null) {
    base.requestedDimension = effectiveRequestedDimension.value;
  }
  return confirmReindex ? { ...base, confirmReindex: true } : base;
}

async function probeEmbedding() {
  embeddingBusy.value = true;
  pendingAction.value = 'probe';
  try {
    const res = await props.wb.request('/api/connection/embedding/probe', {
      method: 'POST',
      body: buildPayload(false),
    });
    const dimModeText = res.requestedDimension
      ? props.wb.l(`指定 ${res.dimension} 维`, `requested ${res.dimension}d`)
      : props.wb.l(`自动探测 ${res.dimension} 维`, `auto ${res.dimension}d`);
    props.wb.notify({
      type: 'success',
      title: props.wb.l(
        `探活通过 · ${dimModeText}（${res.latencyMs || 0}ms）`,
        `Probe passed · ${dimModeText} (${res.latencyMs || 0}ms)`,
      ),
      content: res.requiresReindex
        ? props.wb.l(
            `点击「应用向量化模型」后将确认并后台重建当前 ${res.totalSources} 篇资料的向量索引。`,
            `Click Apply to confirm and rebuild vectors for ${res.totalSources} sources.`,
          )
        : props.wb.l('接口、模型与向量维度均验证通过，可点击「应用向量化模型」保存。', 'Verified. Ready to apply.'),
    });
  } catch (err) {
    props.wb.notify({
      type: 'error',
      title: props.wb.l('向量化探活失败，未修改现有配置', 'Embedding probe failed'),
      content: err?.message || props.wb.l('请检查该渠道密钥、嵌入模型 ID 与所选维度。', 'Check provider key, model ID, and dimension.'),
    });
  } finally {
    embeddingBusy.value = false;
    pendingAction.value = '';
  }
}

async function saveEmbedding(confirmReindex) {
  embeddingBusy.value = true;
  pendingAction.value = 'save';
  try {
    const res = await props.wb.request('/api/connection/embedding', {
      method: 'POST',
      body: buildPayload(confirmReindex),
    });
    if (res?.needsConfirmation) {
      embeddingBusy.value = false;
      pendingAction.value = '';
      const ok = await props.wb.confirmAction({
        title: props.wb.l('确认切换文本向量化模型', 'Confirm Embedding Model Switch'),
        content: res.message,
        positiveText: props.wb.l('确认切换并后台重建', 'Confirm & Rebuild'),
        type: 'warning',
      });
      if (!ok) return;
      await saveEmbedding(true);
      return;
    }

    if (res?.embedding) {
      polledStatus.value = res.embedding;
      syncFormFromStatus(res.embedding, true);
      managePolling(res.embedding);
    }
    await props.wb.loadConnectionStatus();
    const dimText = res?.detectedDimension ? `（${res.detectedDimension} 维）` : '';
    props.wb.notify({
      type: 'success',
      title: props.wb.l(`向量化配置已生效${dimText}`, `Embedding model active${dimText}`),
      content: res?.reindexStarted
        ? props.wb.l('已在后台启动知识库向量重建，重建完成前未完成资料自动走关键词检索兜底。', 'Background re-indexing started with BM25 fallback.')
        : props.wb.l('新配置已保存并生效。', 'Configuration saved and active.'),
    });
  } catch (err) {
    props.wb.notify({
      type: 'error',
      title: props.wb.l('保存向量化配置失败，已保留原配置', 'Failed to update embedding config'),
      content: err?.message || props.wb.l('请检查模型名、维度与渠道连通性后重试。', 'Check model name, dimension, and connectivity.'),
    });
  } finally {
    embeddingBusy.value = false;
    pendingAction.value = '';
  }
}

async function switchBackToBuiltin() {
  form.mode = 'builtin';
  formDirty.value = true;
  pendingAction.value = 'fallback';
  await saveEmbedding(false);
}

async function handleManualReindexClick() {
  if (needsManualReindex.value) {
    await triggerReindex(false, false);
    return;
  }
  const total = Number(indexStats.value.totalSources || 0);
  const isCustom = embeddingStatus.value.mode === 'custom';
  const ok = await props.wb.confirmAction({
    title: props.wb.l('确认全量重建知识库索引', 'Confirm Full Knowledge Reindex'),
    content: props.wb.l(
      `将按最新弹性切片规则与当前向量化模型，在后台重新构建全部 ${total} 篇资料的向量索引${isCustom ? '（外部 API 会产生少量调用费用）' : '（内置模型免费）'}。重建期间仍可正常检索与起草。`,
      `Rebuild vectors for all ${total} sources using the latest chunking rules and active embedding model?`,
    ),
    positiveText: props.wb.l('确认全量重建', 'Rebuild All'),
    type: 'warning',
  });
  if (!ok) return;
  await triggerReindex(false, true);
}

async function triggerReindex(onlyFailed, forceAll = false) {
  embeddingBusy.value = true;
  pendingAction.value = onlyFailed ? 'retry' : 'reindex';
  try {
    const res = await props.wb.request('/api/connection/embedding/reindex', {
      method: 'POST',
      body: { onlyFailed: Boolean(onlyFailed), forceAll: Boolean(forceAll) },
    });
    if (res?.embedding) {
      polledStatus.value = res.embedding;
      managePolling(res.embedding);
    }
    if (res?.started) {
      props.wb.notify({
        type: 'success',
        title: props.wb.l(`已提交 ${res.queuedCount || 0} 篇资料后台重建`, `Queued ${res.queuedCount || 0} sources`),
      });
    } else if (res?.alreadyRunning) {
      props.wb.notify({
        type: 'info',
        title: props.wb.l('已有后台重建任务正在进行中', 'Reindex already in progress'),
      });
    } else {
      props.wb.notify({
        type: 'success',
        title: props.wb.l('当前知识库索引已全部同步', 'All sources already indexed'),
      });
    }
  } catch (err) {
    props.wb.notify({
      type: 'error',
      title: props.wb.l('启动索引重建失败', 'Failed to start reindex'),
      content: err?.message || '',
    });
  } finally {
    embeddingBusy.value = false;
    pendingAction.value = '';
  }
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
