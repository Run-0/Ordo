import { reactive } from 'vue';
import { isCancelledError } from './videoStudioConstants.js';

export function useVideoJobRunner(ctx) {
  const { wb, busy, busyAction, errorMsg, projects, activeProjectId, activeSceneId } = ctx;

  const jobProgress = reactive({
    active: false,
    percent: 0,
    message: '',
    jobId: '',
    indeterminate: false,
    cancelling: false,
  });
  let videoAbortController = null;

  function beginSyncVideoProgress(message, meta = {}) {
    videoAbortController = new AbortController();
    jobProgress.active = true;
    jobProgress.percent = 0;
    jobProgress.message = message || '正在调用大模型处理中…';
    jobProgress.jobId = '';
    jobProgress.indeterminate = true;
    jobProgress.cancelling = false;
    wb.registerVideoTask?.({
      label: meta.label || '视频制作任务',
      jobId: '',
      projectId: meta.projectId !== undefined ? meta.projectId : (activeProjectId.value || ''),
      sceneId: meta.sceneId || '',
      startedAt: meta.startedAt || Date.now(),
      onCancel: stopActiveVideoTask,
    });
    return videoAbortController.signal;
  }

  function endVideoProgress() {
    jobProgress.active = false;
    jobProgress.percent = 0;
    jobProgress.message = '';
    jobProgress.jobId = '';
    jobProgress.indeterminate = false;
    jobProgress.cancelling = false;
    videoAbortController = null;
    wb.clearVideoTask?.();
  }

  async function stopActiveVideoTask() {
    if (!jobProgress.active && !busy.value) return;
    jobProgress.cancelling = true;
    const activeJobId = jobProgress.jobId;
    const ctrl = videoAbortController;
    videoAbortController = null;
    if (ctrl) {
      try { ctrl.abort('USER_CANCELLED'); } catch { /* ignore */ }
    }
    try {
      if (activeJobId) {
        await wb.request(`/api/video/jobs/${activeJobId}/cancel`, {
          method: 'POST',
          body: {},
          timeoutMs: 8000,
        });
      } else {
        await wb.request('/api/ai/cancel', {
          method: 'POST',
          body: {},
          timeoutMs: 8000,
        });
      }
    } catch {
      // Best-effort backend cancel
    }
  }

  async function awaitVideoJob(jobId, fallbackMsg = '任务执行中…', meta = {}) {
    videoAbortController = new AbortController();
    const signal = videoAbortController.signal;
    jobProgress.active = true;
    jobProgress.percent = 5;
    jobProgress.message = fallbackMsg;
    jobProgress.jobId = jobId;
    jobProgress.indeterminate = false;
    jobProgress.cancelling = false;
    wb.registerVideoTask?.({
      label: meta.label || '视频制作任务',
      jobId,
      projectId: meta.projectId !== undefined ? meta.projectId : (activeProjectId.value || ''),
      sceneId: meta.sceneId || '',
      startedAt: meta.startedAt || Date.now(),
      recovered: Boolean(meta.recovered),
      onCancel: stopActiveVideoTask,
    });

    let terminalStatus = '';
    let terminalError = '';
    let terminalResult = null;
    try {
      if (typeof wb.streamSseGet === 'function') {
        await wb.streamSseGet(`/api/video/jobs/${jobId}/stream`, (_ev, data) => {
          if (!data || typeof data !== 'object') return;
          if (typeof data.progress === 'number') {
            jobProgress.percent = Math.max(0, Math.min(100, data.progress));
          }
          if (typeof data.message === 'string' && data.message.trim()) {
            jobProgress.message = data.message.trim();
          }
          if (data.status === 'DONE' || data.status === 'FAILED' || data.status === 'CANCELLED') {
            terminalStatus = data.status;
            terminalError = String(data.errorMessage || data.message || '');
            if (data.data && typeof data.data === 'object') terminalResult = data.data;
            else if (data.result && typeof data.result === 'object') terminalResult = data.result;
          }
        }, { signal });
      }
    } catch (err) {
      if (isCancelledError(err) || signal.aborted) {
        const cancelErr = new Error('已停止生成，原有画面已保留。');
        cancelErr.code = 'USER_CANCELLED';
        cancelErr.cancelled = true;
        throw cancelErr;
      }
    }

    let consecutivePollErrors = 0;
    for (let i = 0; i < 360 && !terminalStatus; i++) {
      if (signal.aborted) {
        const cancelErr = new Error('已停止生成，原有画面已保留。');
        cancelErr.code = 'USER_CANCELLED';
        cancelErr.cancelled = true;
        throw cancelErr;
      }
      try {
        const snap = await wb.request(`/api/video/jobs/${jobId}`, { timeoutMs: 25000, signal });
        consecutivePollErrors = 0;
        const job = snap.job || {};
        if (typeof job.progress === 'number') jobProgress.percent = job.progress;
        if (typeof job.message === 'string' && job.message.trim()) jobProgress.message = job.message.trim();
        if (job.status === 'DONE' || job.status === 'FAILED' || job.status === 'CANCELLED') {
          terminalStatus = job.status;
          terminalError = String(job.errorMessage || '');
          if (job.result && typeof job.result === 'object') terminalResult = job.result;
          break;
        }
      } catch (pollErr) {
        if (isCancelledError(pollErr) || signal.aborted) {
          const cancelErr = new Error('已停止生成，原有画面已保留。');
          cancelErr.code = 'USER_CANCELLED';
          cancelErr.cancelled = true;
          throw cancelErr;
        }
        consecutivePollErrors += 1;
        if (consecutivePollErrors >= 5) {
          throw pollErr;
        }
      }
      await new Promise((r) => window.setTimeout(r, 2000));
    }

    if (terminalStatus === 'CANCELLED') {
      const cancelErr = new Error('已停止生成，原有画面已保留。');
      cancelErr.code = 'USER_CANCELLED';
      cancelErr.cancelled = true;
      throw cancelErr;
    }
    if (terminalStatus === 'FAILED') {
      throw new Error(terminalError || '后台任务执行失败，请稍后重试。');
    }
    if (!terminalStatus) {
      throw new Error('后台任务等待超时，请刷新项目状态查看最新结果。');
    }
    return terminalResult;
  }

  async function resumeRecoveredVideoJob(activeJob, { focusTarget = false } = {}) {
    const jobId = String(activeJob?.id || '').trim();
    if (!jobId) return;
    if (jobProgress.active && jobProgress.jobId === jobId) return;

    const projectId = String(activeJob.projectId || '').trim();
    const sceneId = String(activeJob.sceneId || '').trim();
    const taskLabel = String(activeJob.taskLabel || '视频制作任务').trim();
    const parsedStart = activeJob.createdAt ? Date.parse(activeJob.createdAt) : NaN;
    const startedAt = Number.isFinite(parsedStart) ? parsedStart : Date.now();

    if (projectId && (focusTarget || !activeProjectId.value)) {
      await ctx.loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId });
    }

    let succeeded = false;
    busyAction.value = 'recovered_job';
    try {
      await awaitVideoJob(jobId, `${taskLabel}进行中…`, {
        label: taskLabel,
        projectId,
        sceneId,
        startedAt,
        recovered: true,
      });
      succeeded = true;
      wb.notify?.({ type: 'success', title: `${taskLabel}已完成，已为你同步最新结果` });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成，原有画面已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      try {
        const projRes = await wb.request('/api/video/projects').catch(() => null);
        if (projRes?.projects) projects.value = projRes.projects;
        if (projectId && activeProjectId.value === projectId) {
          await ctx.loadProjectDetail(projectId, { preserveError: !succeeded, targetSceneId: sceneId || activeSceneId.value });
        }
      } catch {
        // ignore refresh error
      }
    }
  }

  return {
    jobProgress,
    beginSyncVideoProgress,
    endVideoProgress,
    stopActiveVideoTask,
    awaitVideoJob,
    resumeRecoveredVideoJob,
  };
}
