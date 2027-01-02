import { reactive, ref, computed, watch, onBeforeUnmount } from 'vue';

const PRESET_DIMS = [256, 512, 1024, 1536, 2048];

function createDefaultStatus() {
  return {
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
  };
}

export function useEmbeddingSettings(wb) {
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
    || wb.connectionData.value?.embedding
    || createDefaultStatus()
  ));

  const providers = computed(() => {
    const list = wb.connectionData.value?.providers;
    return Array.isArray(list) ? list : [];
  });

  const readyProviders = computed(() => (
    providers.value.filter(p => p && (p.hasKey || p.noKeyNeeded))
  ));

  const readyProviderOptions = computed(() => (
    readyProviders.value.map(p => ({ label: p.name, value: p.id }))
  ));

  const indexStats = computed(() => embeddingStatus.value.indexStats || createDefaultStatus().indexStats);
  const reindexJob = computed(() => embeddingStatus.value.reindexJob || createDefaultStatus().reindexJob);
  const failedItems = computed(() => (Array.isArray(indexStats.value.failedItems) ? indexStats.value.failedItems : []));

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
    { label: wb.l('默认（由模型自动决定）', 'Default (auto-detect)'), value: 'auto' },
    { label: wb.l('256 维', '256d'), value: '256' },
    { label: wb.l('512 维（HNSW 索引加速）', '512d (HNSW accelerated)'), value: '512' },
    { label: wb.l('1024 维（HNSW 索引加速）', '1024d (HNSW accelerated)'), value: '1024' },
    { label: wb.l('1536 维（HNSW 索引加速）', '1536d (HNSW accelerated)'), value: '1536' },
    { label: wb.l('2048 维', '2048d'), value: '2048' },
    { label: wb.l('自定义维度（64–4096）', 'Custom (64–4096)'), value: 'custom' },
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
      return wb.l(
        `当前生效：${s.providerName || s.providerId} · ${s.model}${dimSuffix}`,
        `Active: ${s.providerName || s.providerId} · ${s.model}${dimSuffix}`,
      );
    }
    return wb.l(
      `当前生效：内置免费 · ${s.builtinModel || 'BAAI/bge-small-zh-v1.5'}${dimSuffix}`,
      `Active: Built-in · ${s.builtinModel || 'BAAI/bge-small-zh-v1.5'}${dimSuffix}`,
    );
  });

  const indexSummaryLine = computed(() => {
    const s = indexStats.value;
    if (!s.totalSources) {
      return wb.l('知识库暂无资料，导入资料后会自动使用当前模型生成向量索引。', 'No sources yet; imported sources will be indexed automatically.');
    }
    return wb.l(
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
        text: wb.l(`重建中 ${reindexJob.value.processed}/${reindexJob.value.total}`, `Reindexing ${reindexJob.value.processed}/${reindexJob.value.total}`),
      };
    }
    const s = indexStats.value;
    if (!s.totalSources) return null;
    if (s.failedSources > 0) {
      return { type: 'error', text: wb.l(`${s.failedSources} 篇失败`, `${s.failedSources} failed`) };
    }
    if ((s.pendingSources || 0) > 0 || (s.staleSources || 0) > 0) {
      return { type: 'warning', text: wb.l(`待同步 ${s.syncedSources}/${s.totalSources}`, `Pending ${s.syncedSources}/${s.totalSources}`) };
    }
    return { type: 'success', text: wb.l(`已同步 ${s.syncedSources}/${s.totalSources}`, `Synced ${s.syncedSources}/${s.totalSources}`) };
  });

  function syncFormFromStatus(st, force = false) {
    if (!force && initialized.value && formDirty.value) return;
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
    if (force) formDirty.value = false;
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
          const latest = await wb.request('/api/connection/embedding/status');
          if (latest) {
            polledStatus.value = latest;
            if (!latest.reindexJob?.running) {
              stopPolling();
              await wb.loadConnectionStatus();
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

  watch(
    () => wb.connectionData.value?.embedding,
    next => {
      if (next) {
        polledStatus.value = next;
        syncFormFromStatus(next, false);
        managePolling(next);
      }
    },
    { immediate: true },
  );

  watch(
    () => wb.settingsTab.value,
    tab => {
      if (tab === 'embedding' && wb.settingsOpen.value) {
        void refreshEmbeddingStatus(true);
      }
    },
  );

  onBeforeUnmount(stopPolling);

  function markDirty() {
    formDirty.value = true;
  }

  function autoFillFirstCandidate(providerId) {
    const map = embeddingStatus.value.candidateModelsByProvider || {};
    const list = Array.isArray(map[providerId]) ? map[providerId] : [];
    if (list.length) form.model = list[0];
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

  async function refreshEmbeddingStatus(silent = false) {
    if (!silent) refreshing.value = true;
    try {
      const latest = await wb.request('/api/connection/embedding/status');
      if (latest) {
        polledStatus.value = latest;
        syncFormFromStatus(latest, false);
        managePolling(latest);
      }
      if (!silent) await wb.loadConnectionStatus();
    } catch (err) {
      console.debug('[embedding-settings] silent status refresh failed', err);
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
      const res = await wb.request('/api/connection/embedding/probe', {
        method: 'POST',
        body: buildPayload(false),
      });
      const dimModeText = res.requestedDimension
        ? wb.l(`指定 ${res.dimension} 维`, `requested ${res.dimension}d`)
        : wb.l(`自动探测 ${res.dimension} 维`, `auto ${res.dimension}d`);
      wb.notify({
        type: 'success',
        title: wb.l(
          `探活通过 · ${dimModeText}（${res.latencyMs || 0}ms）`,
          `Probe passed · ${dimModeText} (${res.latencyMs || 0}ms)`,
        ),
        content: res.requiresReindex
          ? wb.l(
              `点击「应用向量化模型」后将确认并后台重建当前 ${res.totalSources} 篇资料的向量索引。`,
              `Click Apply to confirm and rebuild vectors for ${res.totalSources} sources.`,
            )
          : wb.l('接口、模型与向量维度均验证通过，可点击「应用向量化模型」保存。', 'Verified. Ready to apply.'),
      });
    } catch (err) {
      wb.notify({
        type: 'error',
        title: wb.l('向量化探活失败，未修改现有配置', 'Embedding probe failed'),
        content: err?.message || wb.l('请检查该渠道密钥、嵌入模型 ID 与所选维度。', 'Check provider key, model ID, and dimension.'),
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
      const res = await wb.request('/api/connection/embedding', {
        method: 'POST',
        body: buildPayload(confirmReindex),
      });
      if (res?.needsConfirmation) {
        embeddingBusy.value = false;
        pendingAction.value = '';
        const ok = await wb.confirmAction({
          title: wb.l('确认切换文本向量化模型', 'Confirm Embedding Model Switch'),
          content: res.message,
          positiveText: wb.l('确认切换并后台重建', 'Confirm & Rebuild'),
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
      await wb.loadConnectionStatus();
      const dimText = res?.detectedDimension ? `（${res.detectedDimension} 维）` : '';
      wb.notify({
        type: 'success',
        title: wb.l(`向量化配置已生效${dimText}`, `Embedding model active${dimText}`),
        content: res?.reindexStarted
          ? wb.l('已在后台启动知识库向量重建，重建完成前未完成资料自动走关键词检索兜底。', 'Background re-indexing started with BM25 fallback.')
          : wb.l('新配置已保存并生效。', 'Configuration saved and active.'),
      });
    } catch (err) {
      wb.notify({
        type: 'error',
        title: wb.l('保存向量化配置失败，已保留原配置', 'Failed to update embedding config'),
        content: err?.message || wb.l('请检查模型名、维度与渠道连通性后重试。', 'Check model name, dimension, and connectivity.'),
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

  async function triggerReindex(onlyFailed, forceAll = false) {
    embeddingBusy.value = true;
    pendingAction.value = onlyFailed ? 'retry' : 'reindex';
    try {
      const res = await wb.request('/api/connection/embedding/reindex', {
        method: 'POST',
        body: { onlyFailed: Boolean(onlyFailed), forceAll: Boolean(forceAll) },
      });
      if (res?.embedding) {
        polledStatus.value = res.embedding;
        managePolling(res.embedding);
      }
      if (res?.started) {
        wb.notify({
          type: 'success',
          title: wb.l(`已提交 ${res.queuedCount || 0} 篇资料后台重建`, `Queued ${res.queuedCount || 0} sources`),
        });
      } else if (res?.alreadyRunning) {
        wb.notify({
          type: 'info',
          title: wb.l('已有后台重建任务正在进行中', 'Reindex already in progress'),
        });
      } else {
        wb.notify({
          type: 'success',
          title: wb.l('当前知识库索引已全部同步', 'All sources already indexed'),
        });
      }
    } catch (err) {
      wb.notify({
        type: 'error',
        title: wb.l('启动索引重建失败', 'Failed to start reindex'),
        content: err?.message || '',
      });
    } finally {
      embeddingBusy.value = false;
      pendingAction.value = '';
    }
  }

  async function handleManualReindexClick() {
    if (needsManualReindex.value) {
      await triggerReindex(false, false);
      return;
    }
    const total = Number(indexStats.value.totalSources || 0);
    const isCustom = embeddingStatus.value.mode === 'custom';
    const ok = await wb.confirmAction({
      title: wb.l('确认全量重建知识库索引', 'Confirm Full Knowledge Reindex'),
      content: wb.l(
        `将按最新弹性切片规则与当前向量化模型，在后台重新构建全部 ${total} 篇资料的向量索引${isCustom ? '（外部 API 会产生少量调用费用）' : '（内置模型免费）'}。重建期间仍可正常检索与起草。`,
        `Rebuild vectors for all ${total} sources using the latest chunking rules and active embedding model?`,
      ),
      positiveText: wb.l('确认全量重建', 'Rebuild All'),
      type: 'warning',
    });
    if (!ok) return;
    await triggerReindex(false, true);
  }

  return {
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
  };
}
