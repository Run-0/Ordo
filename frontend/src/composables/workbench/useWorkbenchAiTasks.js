import { reactive, ref, computed } from 'vue';
import { AiConnectionStatus } from '../../utils/ai-connection.js';
import { AI_TASK_PRESETS, formatMoney, resolveAiTaskPage } from './workbenchFormatters.js';

export function useWorkbenchAiTasks({
  auth,
  authHeaders,
  tryRefreshSession,
  busy,
  request,
  showToast,
  confirmAction,
  runAction,
  navigate,
  onRecoveredTaskFinished,
}) {
  const connectionView = ref(null);
  const connectionData = ref(null);
  const remoteBalanceText = ref('');
  let remoteBalanceSeq = 0;

  const usageLogs = ref([]);
  const usageLogsSummary = ref(null);
  const usageLogsLoading = ref(false);
  const usageLogsError = ref('');
  const usageLogsFilter = ref('all');
  let usageLogsSeq = 0;

  const aiTask = reactive({
    active: false,
    recovered: false,
    cancelling: false,
    page: '',
    subTask: '',
    label: '',
    steps: [],
    startedAt: 0,
    elapsedSec: 0,
    jobId: '',
    projectId: '',
    sceneId: '',
    source: '', // 'workbench' | 'video' | 'lock'
  });
  const videoReturnRequest = ref(null);
  const videoTaskFinishedSeq = ref(0);
  let aiElapsedTimer = null;
  let aiLockPollTimer = null;
  let activeAiAbortController = null;
  let activeVideoCancelHandler = null;

  function getActiveAiSignal() {
    return activeAiAbortController?.signal || null;
  }

  function stopLockPolling() {
    if (aiLockPollTimer) {
      window.clearInterval(aiLockPollTimer);
      aiLockPollTimer = null;
    }
  }

  function startAiElapsedTimer() {
    if (aiElapsedTimer) {
      window.clearInterval(aiElapsedTimer);
      aiElapsedTimer = null;
    }
    aiTask.elapsedSec = Math.max(0, Math.floor((Date.now() - aiTask.startedAt) / 1000));
    aiElapsedTimer = window.setInterval(() => {
      aiTask.elapsedSec = Math.max(0, Math.floor((Date.now() - aiTask.startedAt) / 1000));
    }, 1000);
  }

  function stopAiTask() {
    if (aiElapsedTimer) {
      window.clearInterval(aiElapsedTimer);
      aiElapsedTimer = null;
    }
    aiTask.active = false;
    aiTask.recovered = false;
    aiTask.cancelling = false;
    aiTask.page = '';
    aiTask.subTask = '';
    aiTask.jobId = '';
    aiTask.projectId = '';
    aiTask.sceneId = '';
    aiTask.source = '';
    activeAiAbortController = null;
    activeVideoCancelHandler = null;
  }

  function startAiTask({
    page: targetPage,
    subTask = '',
    label,
    steps,
    startedAt = Date.now(),
    recovered = false,
    jobId = '',
    projectId = '',
    sceneId = '',
    source = 'workbench',
  } = {}) {
    const resolvedPage = resolveAiTaskPage(targetPage, label);
    const preset = resolvedPage ? AI_TASK_PRESETS[resolvedPage] : null;
    aiTask.page = resolvedPage;
    aiTask.subTask = subTask || '';
    aiTask.source = source || 'workbench';
    aiTask.label = label || preset?.label || 'AI 任务';
    aiTask.steps = Array.isArray(steps) && steps.length
      ? [...steps]
      : (preset ? [...preset.steps] : ['正在后台处理中…']);
    aiTask.startedAt = Number.isFinite(startedAt) ? startedAt : Date.now();
    aiTask.recovered = Boolean(recovered);
    aiTask.cancelling = false;
    aiTask.jobId = jobId ? String(jobId) : '';
    aiTask.projectId = projectId ? String(projectId) : '';
    aiTask.sceneId = sceneId ? String(sceneId) : '';
    aiTask.active = true;
    startAiElapsedTimer();
  }

  function registerVideoTask({ label = '视频制作任务', jobId = '', projectId = '', sceneId = '', startedAt = Date.now(), onCancel = null, recovered = false } = {}) {
    stopLockPolling();
    const preset = AI_TASK_PRESETS.video;
    aiTask.page = 'video';
    aiTask.subTask = '';
    aiTask.source = 'video';
    aiTask.label = label || preset.label;
    aiTask.steps = [...preset.steps];
    aiTask.startedAt = Number.isFinite(startedAt) ? startedAt : Date.now();
    aiTask.recovered = Boolean(recovered);
    aiTask.cancelling = false;
    aiTask.jobId = jobId ? String(jobId) : '';
    aiTask.projectId = projectId ? String(projectId) : '';
    aiTask.sceneId = sceneId ? String(sceneId) : '';
    activeVideoCancelHandler = typeof onCancel === 'function' ? onCancel : null;
    aiTask.active = true;
    startAiElapsedTimer();
  }

  function updateVideoTask({ label, jobId, projectId, sceneId } = {}) {
    if (!aiTask.active || aiTask.source !== 'video') return;
    if (typeof label === 'string' && label.trim()) aiTask.label = label.trim();
    if (jobId !== undefined) aiTask.jobId = jobId ? String(jobId) : '';
    if (projectId !== undefined) aiTask.projectId = projectId ? String(projectId) : '';
    if (sceneId !== undefined) aiTask.sceneId = sceneId ? String(sceneId) : '';
  }

  function clearVideoTask() {
    if (aiTask.source !== 'video') return;
    activeVideoCancelHandler = null;
    stopLockPolling();
    stopAiTask();
  }

  async function returnToActiveAiTask() {
    if (!aiTask.page) return false;
    const target = {
      page: aiTask.page,
      jobId: aiTask.jobId,
      projectId: aiTask.projectId,
      sceneId: aiTask.sceneId,
      label: aiTask.label,
    };
    const moved = await navigate(target.page);
    if (moved && target.page === 'video' && (target.projectId || target.sceneId || target.jobId)) {
      videoReturnRequest.value = { seq: Date.now(), ...target };
    }
    return moved;
  }

  const aiConnection = new AiConnectionStatus(
    () => {
      connectionView.value = aiConnection.view();
      connectionData.value = aiConnection.data;
      const lockInfo = connectionView.value?.lockInfo;
      if (aiTask.active && aiTask.source === 'video' && lockInfo?.kind === 'active') {
        if (!aiTask.jobId && lockInfo.jobId) aiTask.jobId = String(lockInfo.jobId);
        if (!aiTask.projectId && lockInfo.projectId) aiTask.projectId = String(lockInfo.projectId);
        if (!aiTask.sceneId && lockInfo.sceneId) aiTask.sceneId = String(lockInfo.sceneId);
      } else if (!aiTask.active && lockInfo?.kind === 'active') {
        const resolvedPage = resolveAiTaskPage(lockInfo.page, lockInfo.taskLabel);
        const preset = resolvedPage ? AI_TASK_PRESETS[resolvedPage] : null;
        const parsedStart = lockInfo.startedAt ? Date.parse(lockInfo.startedAt) : NaN;
        startAiTask({
          page: resolvedPage,
          label: lockInfo.taskLabel || preset?.label || 'AI 任务',
          steps: preset ? preset.steps : ['正在后台处理中…'],
          startedAt: Number.isFinite(parsedStart) ? parsedStart : Date.now(),
          recovered: true,
          jobId: lockInfo.jobId || '',
          projectId: lockInfo.projectId || '',
          sceneId: lockInfo.sceneId || '',
          source: 'lock',
        });
        if (!aiLockPollTimer) {
          aiLockPollTimer = window.setInterval(() => {
            if (!aiConnection.loading) void aiConnection.refresh();
          }, 2000);
        }
      } else if (aiTask.recovered && aiTask.source === 'lock' && lockInfo?.kind !== 'active') {
        stopLockPolling();
        const prevPage = aiTask.page;
        stopAiTask();
        if (prevPage === 'video') {
          videoTaskFinishedSeq.value += 1;
          showToast('后台视频任务已完成，已为你同步最新结果');
        } else if (typeof onRecoveredTaskFinished === 'function') {
          onRecoveredTaskFinished(prevPage);
        }
      }
    },
    {
      getHeaders: authHeaders,
      onUnauthorized: () => (auth.mode === 'multi_tenant' ? tryRefreshSession() : Promise.resolve(false)),
    },
  );
  connectionView.value = aiConnection.view();

  const activeModelLabel = computed(() => {
    const data = connectionData.value;
    if (!data?.configured) return '';
    return [data.providerName || data.provider, data.model].filter(Boolean).join(' · ');
  });

  function loadConnectionStatus() {
    if (auth.mode === 'multi_tenant' && !auth.user) return Promise.resolve(null);
    return aiConnection.refresh();
  }

  async function cancelActiveAiTask() {
    if (!aiTask.active && !activeAiAbortController && !activeVideoCancelHandler) return;
    if (activeVideoCancelHandler) {
      aiTask.cancelling = true;
      const handler = activeVideoCancelHandler;
      try {
        await handler();
      } catch (err) {
        console.debug('[workbench-ai] video cancel handler error', err);
      }
      return;
    }
    if (aiTask.recovered && aiTask.page === 'video' && aiTask.jobId) {
      aiTask.cancelling = true;
      const targetJobId = aiTask.jobId;
      try {
        await request(`/api/video/jobs/${encodeURIComponent(targetJobId)}/cancel`, { method: 'POST', body: {}, timeoutMs: 8000 });
      } catch {
        try {
          await request('/api/ai/cancel', { method: 'POST', body: {}, timeoutMs: 8000 });
        } catch (err) {
          console.debug('[workbench-ai] fallback cancel failed', err);
        }
      }
      stopLockPolling();
      stopAiTask();
      void loadConnectionStatus();
      showToast('已停止后台视频任务，原有画面已保留');
      return;
    }
    aiTask.cancelling = true;
    const ctrl = activeAiAbortController;
    activeAiAbortController = null;
    if (ctrl) {
      try { ctrl.abort('USER_CANCELLED'); } catch (err) { console.debug('[workbench-ai] abort skipped', err); }
    }
    try {
      await request('/api/ai/cancel', { method: 'POST', body: {}, timeoutMs: 8000 });
    } catch (err) {
      console.debug('[workbench-ai] backend cancel failed', err);
    }
    if (aiTask.recovered) {
      stopLockPolling();
      stopAiTask();
      void loadConnectionStatus();
      showToast('已停止后台 AI 生成，原有内容已保留');
    }
  }

  async function runAiTask({ page: targetPage, subTask = '', label, steps, errorRef, task }) {
    if (busy.value || aiTask.active) return;
    stopLockPolling();
    activeAiAbortController = new AbortController();
    startAiTask({ page: targetPage, subTask, label, steps });
    if (errorRef) errorRef.value = '';
    try {
      await task();
    } catch (error) {
      if (error?.cancelled || error?.code === 'USER_CANCELLED') {
        if (errorRef) errorRef.value = '';
        showToast('已停止生成，原有内容已保留');
      } else {
        const message = error instanceof Error ? error.message : 'AI 请求没有完成，原内容已保留。';
        if (errorRef) errorRef.value = message;
        showToast(message, true);
      }
    } finally {
      stopAiTask();
      stopLockPolling();
      void loadConnectionStatus();
    }
  }

  async function clearStaleLock(errorRef = null) {
    const ok = await confirmAction({
      title: '确认解除残留保护锁',
      content: '检测到上次意外退出遗留的保护锁文件。请确认当前没有其他窗口或后台终端正在调用 AI，确认后将清除锁文件并恢复使用。',
      positiveText: '确认解除',
      type: 'warning',
    });
    if (!ok) return;
    await runAction(errorRef, async () => {
      await request('/api/connection/unlock', { method: 'POST', body: {} });
      await loadConnectionStatus();
      showToast('已解除残留保护锁');
    });
  }

  async function loadRemoteBalance() {
    const seq = ++remoteBalanceSeq;
    remoteBalanceText.value = '正在查询账户实时余额…';
    try {
      const data = await request('/api/connection/balance');
      if (seq !== remoteBalanceSeq) return;
      if (data?.checked && typeof data.totalCny === 'number') {
        const provider = aiConnection.data?.providerName || aiConnection.data?.provider || 'DeepSeek';
        remoteBalanceText.value = `${provider} 账户实时余额：${formatMoney(data.totalCny)}（${data.available ? '状态正常' : '暂不可用'}）`;
      } else {
        remoteBalanceText.value = data?.message || '';
      }
    } catch {
      if (seq !== remoteBalanceSeq) return;
      remoteBalanceText.value = '账户实时余额查询失败（不影响本地编辑）。';
    }
  }

  async function loadUsageLogs(status = usageLogsFilter.value) {
    if (auth.mode === 'multi_tenant' && !auth.user) return false;
    const normalized = ['all', 'success', 'failed', 'pending'].includes(status) ? status : 'all';
    usageLogsFilter.value = normalized;
    const seq = ++usageLogsSeq;
    usageLogsLoading.value = true;
    usageLogsError.value = '';
    try {
      const data = await request(`/api/connection/logs?limit=50&status=${encodeURIComponent(normalized)}`);
      if (seq !== usageLogsSeq) return false;
      usageLogs.value = Array.isArray(data?.logs) ? data.logs : [];
      usageLogsSummary.value = data?.summary || null;
      return true;
    } catch (error) {
      if (seq === usageLogsSeq) {
        usageLogsError.value = error instanceof Error ? error.message : '读取 AI 运行记录失败。';
      }
      return false;
    } finally {
      if (seq === usageLogsSeq) usageLogsLoading.value = false;
    }
  }

  function selectActiveModel(providerId, model) {
    return runAction(null, async () => {
      const updated = await request('/api/connection/active-model', {
        method: 'POST',
        body: { providerId, model },
      });
      await loadConnectionStatus();
      const label = updated?.providerName ? `${updated.providerName} · ${updated.model}` : model;
      showToast(`已切换模型：${label}`);
    });
  }

  function syncProviderModels(providerId) {
    return runAction(null, async () => {
      const res = await request('/api/connection/provider/sync', {
        method: 'POST',
        body: { providerId },
      });
      await loadConnectionStatus();
      const count = Array.isArray(res?.observedModelIds) ? res.observedModelIds.length : 0;
      showToast(count ? `已同步 ${count} 个可用模型` : '模型列表已刷新');
    });
  }

  function resetAiStateOnLogout() {
    stopLockPolling();
    stopAiTask();
    aiConnection.invalidate();
    remoteBalanceText.value = '';
    usageLogs.value = [];
    usageLogsSummary.value = null;
    usageLogsError.value = '';
  }

  return {
    aiConnection,
    connectionView,
    connectionData,
    activeModelLabel,
    aiTask,
    videoReturnRequest,
    videoTaskFinishedSeq,
    remoteBalanceText,
    usageLogs,
    usageLogsSummary,
    usageLogsLoading,
    usageLogsError,
    usageLogsFilter,
    getActiveAiSignal,
    registerVideoTask,
    updateVideoTask,
    clearVideoTask,
    returnToActiveAiTask,
    cancelActiveAiTask,
    runAiTask,
    clearStaleLock,
    loadConnectionStatus,
    loadRemoteBalance,
    loadUsageLogs,
    selectActiveModel,
    syncProviderModels,
    resetAiStateOnLogout,
  };
}
