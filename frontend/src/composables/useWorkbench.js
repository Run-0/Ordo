import { reactive, ref, computed, watch } from 'vue';
import { AiConnectionStatus } from '../utils/ai-connection.js';
import { PAGE_NAMES, ACCENT_PRESETS, BG_PRESETS, resolveAccentPreset, resolveBgPreset } from '../theme.js';
import { normalizeLocale, getPageTitle, getStatusLabel } from '../i18n/index.js';

const PREFS_KEY = 'workbench.prefs.v1';
const VALID_FONT_SIZES = new Set(['s', 'm', 'l']);

function loadPrefs() {
  let raw = {};
  try {
    raw = JSON.parse(window.localStorage.getItem(PREFS_KEY) || '{}') || {};
  } catch {
    raw = {};
  }
  return {
    themeMode: ['light', 'dark', 'system'].includes(raw.themeMode) ? raw.themeMode : 'light',
    accentColor: Object.hasOwn(ACCENT_PRESETS, raw.accentColor) ? raw.accentColor : 'coral',
    bgPreset: Object.hasOwn(BG_PRESETS, raw.bgPreset) ? raw.bgPreset : 'clean',
    liquidGlass: raw.liquidGlass === true,
    locale: normalizeLocale(raw.locale),
    fontSize: VALID_FONT_SIZES.has(raw.fontSize) ? raw.fontSize : 'm',
    sidebarDefault: ['expanded', 'collapsed', 'remember'].includes(raw.sidebarDefault) ? raw.sidebarDefault : 'expanded',
    lastSidebarCollapsed: raw.lastSidebarCollapsed === true,
    defaultAiVerify: raw.defaultAiVerify === true,
    askBeforeLeave: raw.askBeforeLeave !== false,
  };
}

function applyFontSize(size) {
  const safe = VALID_FONT_SIZES.has(size) ? size : 'm';
  document.documentElement.dataset.font = safe;
  document.documentElement.style.zoom = '';
}

function applyAppearanceToDocument({ dark, accent, bgPreset, liquidGlass, locale }) {
  const root = document.documentElement;
  const preset = resolveAccentPreset(accent);
  const bg = resolveBgPreset(bgPreset);
  root.dataset.theme = dark ? 'dark' : 'light';
  root.dataset.accent = preset.id;
  root.dataset.bg = bg.id;
  root.dataset.glass = liquidGlass ? 'liquid' : 'standard';
  root.dataset.browser = /firefox/i.test(navigator.userAgent || '') ? 'firefox' : 'chromium';
  root.lang = locale === 'en-US' ? 'en' : 'zh-CN';
  root.style.colorScheme = dark ? 'dark' : 'light';
  root.style.setProperty('--accent', preset.primary);
  root.style.setProperty('--accent-text', dark ? (preset.darkText || preset.suppl) : preset.primary);
  root.style.setProperty('--accent-hover', preset.hover);
  root.style.setProperty('--accent-pressed', preset.pressed);
  root.style.setProperty('--accent-suppl', preset.suppl);
  root.style.setProperty('--accent-soft', preset.soft);
  root.style.setProperty('--accent-ring', preset.ring);
  root.style.setProperty('--accent-border', preset.border);
}

const numberFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 });
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });

export function formatNumber(value) {
  return typeof value === 'number' && Number.isFinite(value) ? numberFormat.format(value) : '—';
}

export function formatRate(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `${formatNumber(value * 100)}%` : '—';
}

export function formatMoney(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `¥${value.toFixed(2)}` : '—';
}

export function formatDate(value) {
  if (!value) return '时间未记录';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '时间未记录' : dateFormat.format(parsed);
}

export function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(String(value));
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function sortNewest(items, key = 'createdAt') {
  return [...items].sort((a, b) => (Date.parse(b[key]) || 0) - (Date.parse(a[key]) || 0));
}

export function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunk = 0x8000;
  let binary = '';
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

export function formatElapsed(seconds) {
  const sec = Math.max(0, Math.floor(Number(seconds) || 0));
  const mm = String(Math.floor(sec / 60)).padStart(2, '0');
  const ss = String(sec % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

const AI_TASK_PRESETS = {
  diagnose: {
    page: 'diagnose',
    label: 'AI 诊断',
    steps: ['梳理发布时间线与各篇互动数据', '对照高赞与掉队笔记正文开头', '生成大白话改法建议与测试选题'],
  },
  planning: {
    page: 'planning',
    label: '生成选题建议',
    steps: ['扫描知识库资料与历史已发覆盖度', '匹配聚焦方向并过滤撞车题目', '生成可直接开写的新选题建议'],
  },
  idea: {
    page: 'idea',
    label: '评估新想法',
    steps: ['对照账号定位与现有知识库匹配度', '评估读者痛点与支撑依据是否足够', '给出可直接落地的标题与切入角度'],
  },
  studio: {
    page: 'studio',
    label: 'AI 创作处理',
    steps: ['按定位检索并读取关联资料切片', '围绕真实依据组织正文与引文标注', '校验格式并准备人工审校结果'],
  },
  video: {
    page: 'video',
    label: '视频制作任务',
    steps: ['调用模型或渲染引擎生成视频画面', '执行自动质检与音画合成', '同步最新预览与成片结果'],
  },
};

function resolveAiTaskPage(pageHint, taskLabel) {
  const hint = typeof pageHint === 'string' ? pageHint.trim() : '';
  if (hint && Object.hasOwn(AI_TASK_PRESETS, hint)) {
    return hint;
  }
  const clean = typeof taskLabel === 'string' ? taskLabel.trim() : '';
  if (!clean) return '';
  if (clean === '视频分镜脚本') return 'studio';
  if (clean.startsWith('视频')) return 'video';
  if (clean.includes('选题')) return 'planning';
  if (clean.includes('想法')) return 'idea';
  if (clean.includes('起草') || clean.includes('微调') || clean.includes('核查')) return 'studio';
  if (clean.includes('诊断')) return 'diagnose';
  return '';
}

export function useWorkbench() {
  const state = ref(null);
  const report = ref(null);
  const reportLoading = ref(false);
  const reportError = ref('');
  const busy = ref(false);
  const bootLoading = ref(true);
  const bootError = ref('');

  const prefs = reactive(loadPrefs());
  const mediaDarkQuery = typeof window !== 'undefined' && window.matchMedia
    ? window.matchMedia('(prefers-color-scheme: dark)')
    : null;
  const systemDark = ref(Boolean(mediaDarkQuery?.matches));
  if (mediaDarkQuery) {
    const onSchemeChange = ev => { systemDark.value = ev.matches; };
    if (typeof mediaDarkQuery.addEventListener === 'function') {
      mediaDarkQuery.addEventListener('change', onSchemeChange);
    }
  }
  const resolvedDark = computed(() => (
    prefs.themeMode === 'dark' || (prefs.themeMode === 'system' && systemDark.value)
  ));
  const isEn = computed(() => prefs.locale === 'en-US');
  function l(zh, en) {
    return prefs.locale === 'en-US' ? en : zh;
  }
  function statusLabel(status) {
    return getStatusLabel(status, prefs.locale);
  }
  const sidebarCollapsed = ref(prefs.sidebarDefault === 'collapsed' || (prefs.sidebarDefault === 'remember' && prefs.lastSidebarCollapsed));
  applyFontSize(prefs.fontSize);
  applyAppearanceToDocument({
    dark: resolvedDark.value,
    accent: prefs.accentColor,
    bgPreset: prefs.bgPreset,
    liquidGlass: prefs.liquidGlass,
    locale: prefs.locale,
  });
  watch([prefs, resolvedDark], () => {
    applyFontSize(prefs.fontSize);
    applyAppearanceToDocument({
      dark: resolvedDark.value,
      accent: prefs.accentColor,
      bgPreset: prefs.bgPreset,
      liquidGlass: prefs.liquidGlass,
      locale: prefs.locale,
    });
    if (typeof document !== 'undefined') {
      document.title = `${getPageTitle(page.value, prefs.locale)} · Ordo`;
    }
    try {
      window.localStorage.setItem(PREFS_KEY, JSON.stringify({ ...prefs }));
    } catch {
      // 浏览器禁用本地存储时，偏好仅在本次会话生效。
    }
  });
  watch(sidebarCollapsed, value => {
    prefs.lastSidebarCollapsed = value;
  });
  const settingsOpen = ref(false);
  const settingsTab = ref('prefs');

  const sourcePrefillTitle = ref('');
  const sourceTab = ref('all');
  const studioTab = ref('write');

  const selectedId = ref(null);
  const allowPublishedView = ref(false);
  const allowApprovedView = ref(false);
  const studioDismissed = ref(false);
  const lastDismissedId = ref(null);
  const pendingRefineInstruction = ref('');
  const editorTitle = ref('');
  const editorBody = ref('');
  const editorBaseline = reactive({ title: '', body: '' });

  const metricsDirty = ref(false);
  const profileDirty = ref(false);
  const metricsSelected = ref('');

  const toast = reactive({ message: '', error: false, key: 0 });
  let toastTimer = null;

  const confirmModal = reactive({
    show: false,
    title: '确认操作',
    content: '',
    positiveText: '确定',
    negativeText: '取消',
    type: 'primary',
  });
  let pendingConfirmResolver = null;

  function confirmAction({
    title = '确认操作',
    content = '',
    positiveText = '确定',
    negativeText = '取消',
    type = 'primary',
  } = {}) {
    if (pendingConfirmResolver) {
      pendingConfirmResolver(false);
      pendingConfirmResolver = null;
    }
    return new Promise(resolve => {
      pendingConfirmResolver = resolve;
      confirmModal.title = title;
      confirmModal.content = content;
      confirmModal.positiveText = positiveText;
      confirmModal.negativeText = negativeText;
      confirmModal.type = type;
      confirmModal.show = true;
    });
  }

  function resolveConfirm(accepted) {
    confirmModal.show = false;
    const done = pendingConfirmResolver;
    pendingConfirmResolver = null;
    if (done) done(Boolean(accepted));
  }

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

  let reportSequence = 0;

  const auth = reactive({
    mode: 'local',
    mailMode: 'console',
    user: null,
    ready: false,
  });
  let accessToken = '';
  let refreshPromise = null;

  const authRequired = computed(() => auth.mode === 'multi_tenant' && !auth.user);

  function setSession(data) {
    accessToken = typeof data?.accessToken === 'string' ? data.accessToken : '';
    auth.user = data?.user && typeof data.user === 'object' ? data.user : null;
  }

  function clearSession() {
    accessToken = '';
    auth.user = null;
  }

  function authHeaders() {
    return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
  }

  async function tryRefreshSession() {
    if (refreshPromise) return refreshPromise;
    refreshPromise = (async () => {
      try {
        const res = await fetch('/api/auth/refresh', {
          method: 'POST',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
          body: '{}',
          signal: AbortSignal.timeout(15000),
        });
        if (!res.ok) {
          clearSession();
          return false;
        }
        const data = await res.json();
        if (!data?.accessToken || !data?.user) {
          clearSession();
          return false;
        }
        setSession(data);
        return true;
      } catch {
        clearSession();
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
    return refreshPromise;
  }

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

  async function cancelActiveAiTask() {
    if (!aiTask.active && !activeAiAbortController && !activeVideoCancelHandler) return;
    if (activeVideoCancelHandler) {
      aiTask.cancelling = true;
      const handler = activeVideoCancelHandler;
      try {
        await handler();
      } catch {
        // Best-effort cancel handled by video page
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
        } catch {
          // Best-effort backend cancel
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
      try { ctrl.abort('USER_CANCELLED'); } catch { /* ignore */ }
    }
    try {
      await request('/api/ai/cancel', { method: 'POST', body: {}, timeoutMs: 8000 });
    } catch {
      // Best-effort backend cancel
    }
    if (aiTask.recovered) {
      stopLockPolling();
      stopAiTask();
      void loadConnectionStatus();
      showToast('已停止后台 AI 生成，原有内容已保留');
    }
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
        } else if (state.value) {
          void (async () => {
            try {
              state.value = validateState(await request('/api/state'));
              syncEditorFromCurrent();
              if (prevPage === 'diagnose' || prevPage === 'report' || page.value === 'diagnose' || page.value === 'report') {
                void loadReport();
              }
              showToast('后台 AI 任务已完成，已为你同步最新结果');
            } catch { /* 刷新失败时用户仍可手动刷新 */ }
          })();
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

  const currentItem = computed(() => state.value?.items?.find(item => item.id === selectedId.value) || null);

  const editorDirty = computed(() => {
    const item = currentItem.value;
    if (!item || item.status === 'published') return false;
    return editorTitle.value !== editorBaseline.title || editorBody.value !== editorBaseline.body;
  });

  let notifierApi = null;

  function registerNotifier(api) {
    notifierApi = api || null;
  }

  function notify(options) {
    const opts = typeof options === 'string' ? { title: options } : (options || {});
    const type = ['success', 'warning', 'error', 'info'].includes(opts.type) ? opts.type : 'info';
    const title = String(opts.title || '').trim();
    const content = opts.content != null && String(opts.content).trim() ? String(opts.content).trim() : undefined;
    if (!title && !content) return;
    const duration = typeof opts.duration === 'number'
      ? opts.duration
      : (type === 'error' || type === 'warning' ? 8000 : 4500);

    if (notifierApi && typeof notifierApi[type] === 'function') {
      notifierApi[type]({
        title: title || content,
        content: title ? content : undefined,
        duration,
        keepAliveOnHover: true,
        closable: true,
      });
      return;
    }

    // Fallback before NotificationBridge mounts
    window.clearTimeout(toastTimer);
    toast.message = content ? `${title}：${content}` : title;
    toast.error = type === 'error';
    toast.key += 1;
    toastTimer = window.setTimeout(() => {
      toast.message = '';
    }, duration);
  }

  function showToast(message, isError = false) {
    if (!message) return;
    notify({
      type: isError ? 'error' : 'success',
      title: message,
      duration: isError ? 8000 : 4500,
    });
  }

  function validateState(data) {
    if (!data || data.schemaVersion !== 1 || !data.profile || !Array.isArray(data.items) || !Array.isArray(data.sources) || !Array.isArray(data.events)) {
      throw new Error('本地服务返回的数据结构不完整。');
    }
    return data;
  }

  function shouldSkipAutoRefresh(path) {
    return [
      '/api/auth/login',
      '/api/auth/register',
      '/api/auth/refresh',
      '/api/auth/send-code',
      '/api/auth/reset-password',
      '/api/auth/logout',
    ].includes(path);
  }

  async function rawFetch(path, options = {}) {
    const controller = new AbortController();
    const method = options.method || 'GET';
    const requestBody = options.body === undefined && ['POST', 'PATCH', 'DELETE'].includes(method) ? {} : options.body;
    const isVideoLongCall = (method === 'POST' || method === 'PUT') && /^\/api\/video\//.test(path);
    const isLongAiCall = (method === 'POST' || method === 'PUT') && (
      /^\/api\/items\/[^/]+\/(?:ai-draft|ai-refine|review)$/.test(path)
      || isVideoLongCall
      || path === '/api/plan/ai-suggest'
      || path === '/api/plan/evaluate-idea'
      || path === '/api/report/ai-diagnose'
    );
    const defaultTimeoutMs = isVideoLongCall ? 420000 : (isLongAiCall ? 180000 : 20000);
    const timeoutMs = Number.isFinite(options.timeoutMs) ? options.timeoutMs : defaultTimeoutMs;
    let userAborted = false;
    const externalSignal = options.signal || (isLongAiCall && !isVideoLongCall ? activeAiAbortController?.signal : null);
    const onExternalAbort = () => {
      userAborted = true;
      controller.abort('USER_CANCELLED');
    };
    if (externalSignal) {
      if (externalSignal.aborted) {
        onExternalAbort();
      } else {
        externalSignal.addEventListener('abort', onExternalAbort, { once: true });
      }
    }
    const timeout = window.setTimeout(() => controller.abort('TIMEOUT'), timeoutMs);
    const perform = () => {
      const isFormData = typeof FormData !== 'undefined' && requestBody instanceof FormData;
      const headers = {
        Accept: options.accept || 'application/json',
        ...authHeaders(),
        ...(requestBody === undefined || isFormData ? {} : { 'Content-Type': 'application/json' }),
      };
      return fetch(path, {
        method,
        credentials: 'same-origin',
        cache: 'no-store',
        signal: controller.signal,
        headers,
        body: requestBody === undefined ? undefined : (isFormData ? requestBody : JSON.stringify(requestBody)),
      });
    };
    try {
      let response = await perform();
      if (response.status === 401 && auth.mode === 'multi_tenant' && !shouldSkipAutoRefresh(path)) {
        const refreshed = await tryRefreshSession();
        if (refreshed) {
          response = await perform();
        } else {
          clearSession();
        }
      }
      return response;
    } catch (error) {
      if (userAborted || externalSignal?.aborted) {
        const cancelledErr = new Error('已停止生成，原有内容已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      if (error.name === 'AbortError') throw new Error('请求超时，请检查状态后重试。');
      if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认服务已启动。');
      throw error;
    } finally {
      window.clearTimeout(timeout);
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort);
      }
    }
  }

  async function request(path, options = {}) {
    const method = options.method || 'GET';
    const response = await rawFetch(path, options);
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error(method === 'GET' ? '本地服务没有返回有效数据。' : '服务返回格式异常，请刷新确认。');
    }
    if (!response.ok) {
      const failure = new Error(typeof data?.error === 'string' ? data.error : '操作未完成，请稍后重试。');
      if (typeof data?.code === 'string') failure.code = data.code;
      if (data && typeof data === 'object') failure.data = data;
      throw failure;
    }
    return data;
  }

  async function streamSseGet(path, onEvent, options = {}) {
    const signal = options?.signal || null;
    const response = await rawFetch(path, {
      method: 'GET',
      accept: 'text/event-stream',
      timeoutMs: 900000,
      signal,
    });
    if (!response.ok || !response.body) {
      throw new Error('进度流连接失败。');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    const onAbort = () => {
      try { void reader.cancel(); } catch { /* ignore */ }
    };
    if (signal) {
      if (signal.aborted) onAbort();
      else signal.addEventListener('abort', onAbort, { once: true });
    }
    const dispatch = block => {
      if (!block.trim()) return;
      let eventName = 'message';
      const dataLines = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith('event:')) eventName = rawLine.slice(6).trim();
        else if (rawLine.startsWith('data:')) dataLines.push(rawLine.slice(5).trim());
      }
      if (!dataLines.length) return;
      try {
        const parsed = JSON.parse(dataLines.join('\n'));
        if (typeof onEvent === 'function') onEvent(eventName, parsed);
      } catch {
        // Ignore keepalive / malformed chunk
      }
    };
    try {
      while (true) {
        if (signal?.aborted) {
          const cancelledErr = new Error('已停止生成，原有内容已保留。');
          cancelledErr.code = 'USER_CANCELLED';
          cancelledErr.cancelled = true;
          throw cancelledErr;
        }
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf('\n\n')) !== -1) {
          const block = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          dispatch(block);
        }
      }
      if (buffer.trim()) dispatch(buffer);
    } catch (err) {
      if (signal?.aborted) {
        const cancelledErr = new Error('已停止生成，原有内容已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      throw err;
    } finally {
      if (signal) signal.removeEventListener('abort', onAbort);
      reader.releaseLock();
    }
  }

  async function requestSse(path, { body = {}, onStatus = null, onDelta = null, signal = null } = {}) {
    const activeSignal = signal || activeAiAbortController?.signal || null;
    const response = await rawFetch(path, {
      method: 'POST',
      body,
      accept: 'text/event-stream',
      signal: activeSignal,
    });
    const contentType = String(response.headers?.get?.('content-type') || '').toLowerCase();
    if (!response.ok || !contentType.includes('text/event-stream') || !response.body) {
      let data;
      try {
        data = await response.json();
      } catch {
        throw new Error('服务返回格式异常，请刷新确认。');
      }
      if (!response.ok) {
        const failure = new Error(typeof data?.error === 'string' ? data.error : '操作未完成，请稍后重试。');
        if (typeof data?.code === 'string') failure.code = data.code;
        if (data && typeof data === 'object') failure.data = data;
        throw failure;
      }
      return data;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let finalResult = null;
    let streamError = null;
    const onAbort = () => {
      try { void reader.cancel(); } catch { /* ignore */ }
    };
    if (activeSignal) {
      if (activeSignal.aborted) onAbort();
      else activeSignal.addEventListener('abort', onAbort, { once: true });
    }

    const handleBlock = block => {
      if (!block.trim()) return;
      let eventName = 'message';
      const dataLines = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith('event:')) eventName = rawLine.slice(6).trim();
        else if (rawLine.startsWith('data:')) dataLines.push(rawLine.slice(5).trim());
      }
      if (!dataLines.length) return;
      let parsed;
      try { parsed = JSON.parse(dataLines.join('\n')); } catch { return; }
      if (eventName === 'status') {
        if (typeof onStatus === 'function' && typeof parsed?.message === 'string') onStatus(parsed.message);
      } else if (eventName === 'delta') {
        if (typeof onDelta === 'function') onDelta(parsed);
      } else if (eventName === 'done') {
        finalResult = parsed;
      } else if (eventName === 'error') {
        const err = new Error(typeof parsed?.error === 'string' ? parsed.error : 'AI 生成没有完成，原稿已保留。');
        if (typeof parsed?.code === 'string') err.code = parsed.code;
        if (err.code === 'USER_CANCELLED') err.cancelled = true;
        if (parsed && typeof parsed === 'object') err.data = parsed;
        streamError = err;
      }
    };

    try {
      while (true) {
        if (activeSignal?.aborted) {
          const cancelledErr = new Error('已停止生成，原稿已保留。');
          cancelledErr.code = 'USER_CANCELLED';
          cancelledErr.cancelled = true;
          throw cancelledErr;
        }
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() ?? '';
        for (const block of blocks) handleBlock(block);
      }
      buffer += decoder.decode();
      if (buffer.trim()) handleBlock(buffer);
    } catch (err) {
      if (activeSignal?.aborted) {
        const cancelledErr = new Error('已停止生成，原稿已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      throw err;
    } finally {
      if (activeSignal) activeSignal.removeEventListener('abort', onAbort);
      reader.releaseLock();
    }

    if (streamError) throw streamError;
    if (finalResult === null) throw new Error('流式连接意外中断，已保留原稿。');
    return finalResult;
  }

  function syncEditorFromCurrent(force = false) {
    let target = currentItem.value;
    const validCurrent = Boolean(
      target
      && !target.archived
      && (target.status !== 'published' || allowPublishedView.value)
      && (target.status !== 'approved' || allowApprovedView.value),
    );
    if (!validCurrent) {
      const active = studioDismissed.value
        ? []
        : sortNewest((state.value?.items || []).filter(item => !item.archived && !['published', 'approved'].includes(item.status)));
      if (active.length) {
        allowPublishedView.value = false;
        allowApprovedView.value = false;
        selectedId.value = active[0].id;
        target = active[0];
        force = true;
      } else {
        selectedId.value = null;
        editorTitle.value = '';
        editorBody.value = '';
        editorBaseline.title = '';
        editorBaseline.body = '';
        return;
      }
    }
    if (force || !editorDirty.value) {
      editorTitle.value = target.title || '';
      editorBody.value = target.body || '';
      editorBaseline.title = target.title || '';
      editorBaseline.body = target.body || '';
      if (target.status === 'published') studioTab.value = 'write';
    }
  }

  function clearStudioView() {
    if (selectedId.value) lastDismissedId.value = selectedId.value;
    studioDismissed.value = true;
    allowApprovedView.value = false;
    allowPublishedView.value = false;
    selectedId.value = null;
    editorTitle.value = '';
    editorBody.value = '';
    editorBaseline.title = '';
    editorBaseline.body = '';
  }

  async function writeState(path, method, body, options = {}) {
    state.value = validateState(await request(path, { method, body }));
    if (options.metricsSelected !== undefined) metricsSelected.value = options.metricsSelected;
    syncEditorFromCurrent(Boolean(options.editorRefresh));
    return state.value;
  }

  function applyServerState(nextState, options = {}) {
    state.value = validateState(nextState);
    syncEditorFromCurrent(Boolean(options.editorRefresh));
    return state.value;
  }

  async function runAction(errorRef, task) {
    if (busy.value) return;
    busy.value = true;
    if (errorRef) errorRef.value = '';
    try {
      await task();
    } catch (error) {
      const message = error instanceof Error ? error.message : '操作没有完成，输入已保留。';
      if (errorRef) errorRef.value = message;
      showToast(message, true);
    } finally {
      busy.value = false;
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

  function loadConnectionStatus() {
    if (auth.mode === 'multi_tenant' && !auth.user) return Promise.resolve(null);
    return aiConnection.refresh();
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

  async function loadReport() {
    const seq = ++reportSequence;
    reportLoading.value = true;
    reportError.value = '';
    try {
      const next = await request('/api/report');
      if (seq !== reportSequence) return false;
      report.value = next;
      return true;
    } catch (error) {
      if (seq === reportSequence) reportError.value = error.message;
      return false;
    } finally {
      if (seq === reportSequence) reportLoading.value = false;
    }
  }

  function pageFromHash() {
    const candidate = window.location.hash.slice(1);
    if (candidate === 'settings') {
      window.setTimeout(() => openSettings('profile'), 0);
      return 'planning';
    }
    if (candidate === 'overview') return 'planning';
    return Object.hasOwn(PAGE_NAMES, candidate) ? candidate : 'planning';
  }

  const page = ref(pageFromHash());

  async function confirmLeaveEditor() {
    if (!editorDirty.value) return true;
    const ok = await confirmAction({
      title: '离开当前编辑？',
      content: '当前内容有尚未保存的修改，离开会丢失输入，确定继续吗？',
      positiveText: '离开并丢弃',
      negativeText: '留在当前页',
      type: 'warning',
    });
    if (!ok) return false;
    syncEditorFromCurrent(true);
    return true;
  }

  function openSettings(tab = 'prefs') {
    settingsOpen.value = true;
    settingsTab.value = ['prefs', 'profile', 'ai', 'embedding', 'logs', 'archived', 'account'].includes(tab) ? tab : 'prefs';
    if (settingsTab.value === 'ai') loadRemoteBalance();
    if (settingsTab.value === 'logs') void loadUsageLogs();
  }

  function closeSettings() {
    settingsOpen.value = false;
  }

  async function navigate(targetPage, options = {}) {
    if (targetPage === 'settings') {
      openSettings('prefs');
      return false;
    }
    if (!Object.hasOwn(PAGE_NAMES, targetPage) || busy.value) return false;
    settingsOpen.value = false;
    if (page.value === 'studio' && targetPage !== 'studio' && !(await confirmLeaveEditor())) return false;
    if (page.value === 'studio' && targetPage !== 'studio') {
      if (options.keepApproved !== true) allowApprovedView.value = false;
    }
    if (targetPage === 'studio' && options.allowPublished !== true) {
      allowPublishedView.value = false;
    }
    if (targetPage === 'studio' && options.allowApproved === false) {
      allowApprovedView.value = false;
    }
    page.value = targetPage;
    document.title = `${getPageTitle(targetPage, prefs.locale)} · Ordo`;
    if (options.updateHistory !== false && window.location.hash !== `#${targetPage}`) {
      window.history.pushState(null, '', `#${targetPage}`);
    }
    if (options.focus !== false && state.value) {
      window.setTimeout(() => {
        document.getElementById(`${targetPage}-title`)?.focus({ preventScroll: true });
        window.scrollTo({ top: 0, behavior: 'instant' });
      }, 0);
    }
    if (targetPage === 'studio' && state.value) {
      syncEditorFromCurrent();
      if (!busy.value && !connectionData.value) void loadConnectionStatus();
    }
    if (targetPage === 'video' && state.value && !busy.value && !connectionData.value) {
      void loadConnectionStatus();
    }
    if ((targetPage === 'report' || targetPage === 'diagnose') && state.value) {
      if (!report.value && !reportLoading.value) loadReport();
      if (!busy.value && !connectionData.value) void loadConnectionStatus();
    }
    return true;
  }

  async function openItem(id, { allowPublished = false, allowApproved } = {}) {
    const target = state.value?.items?.find(item => item.id === id);
    if (busy.value || !target) return;
    const changed = id !== selectedId.value;
    if (changed && !(await confirmLeaveEditor())) return;
    studioDismissed.value = false;
    allowPublishedView.value = allowPublished;
    allowApprovedView.value = allowApproved !== undefined ? Boolean(allowApproved) : target.status === 'approved';
    selectedId.value = id;
    if (!(await navigate('studio', { focus: false, allowPublished, allowApproved: allowApprovedView.value }))) return;
    studioTab.value = 'write';
    syncEditorFromCurrent(true);
  }

  async function openStudioWithRefine(instruction, preferredId = null) {
    const clean = String(instruction || '').trim().slice(0, 300);
    if (!clean || busy.value) return false;
    const editableWithBody = sortNewest(
      (state.value?.items || []).filter(
        item => !item.archived && item.status !== 'published' && String(item.body || '').trim().length > 0,
      ),
    );
    const target = (preferredId && editableWithBody.find(item => item.id === preferredId))
      || editableWithBody.find(item => item.id === selectedId.value)
      || editableWithBody[0]
      || null;
    if (!target) {
      showToast('当前没有待修改的草稿，请先去「待写选题」写一篇正文再来微调。', true);
      return false;
    }
    pendingRefineInstruction.value = clean;
    await openItem(target.id);
    return true;
  }

  async function saveEditorIfDirty() {
    const item = currentItem.value;
    if (!item || !editorDirty.value) return;
    const title = editorTitle.value.trim();
    const body = editorBody.value;
    if (!title) throw new Error('请填写标题后再保存。');
    if (item.status === 'published') throw new Error('已发布内容不能修改。');
    await writeState(
      `/api/items/${encodeURIComponent(item.id)}`,
      'PATCH',
      { title, body, expectedRevision: item.revision },
      { editorRefresh: true },
    );
  }

  async function enterWorkspace() {
    loadConnectionStatus();
    state.value = validateState(await request('/api/state'));
    document.title = `${getPageTitle(page.value, prefs.locale)} · Ordo`;
    syncEditorFromCurrent(true);
    if (page.value === 'report' || page.value === 'diagnose') loadReport();
  }

  async function boot() {
    if (busy.value && !bootLoading.value) return;
    bootLoading.value = true;
    bootError.value = '';
    try {
      const healthRes = await fetch('/api/health', {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout(15000),
      });
      if (healthRes.ok) {
        const health = await healthRes.json();
        auth.mode = health?.authMode === 'multi_tenant' ? 'multi_tenant' : 'local';
        auth.mailMode = typeof health?.mailMode === 'string' ? health.mailMode : 'console';
      }
      if (auth.mode === 'multi_tenant') {
        const resumed = await tryRefreshSession();
        auth.ready = true;
        if (!resumed) return;
      } else {
        auth.user = { id: 1, email: 'local@workbench.invalid', displayName: '本地用户', role: 'admin' };
        auth.ready = true;
      }
      await enterWorkspace();
    } catch (error) {
      bootError.value = error instanceof Error ? error.message : '读取状态失败';
    } finally {
      bootLoading.value = false;
    }
  }

  async function fetchAuthCaptcha() {
    return request('/api/auth/captcha');
  }

  async function verifyAuthCaptcha({ challengeId, offsetX, durationMs, trail }) {
    return request('/api/auth/captcha/verify', {
      method: 'POST',
      body: { challengeId, offsetX, durationMs, trail },
    });
  }

  async function sendAuthCode({ email, purpose, captchaToken }) {
    return request('/api/auth/send-code', { method: 'POST', body: { email, purpose, captchaToken } });
  }

  async function registerAccount({ email, code, password, displayName }) {
    const res = await request('/api/auth/register', {
      method: 'POST',
      body: { email, code, password, displayName },
    });
    setSession(res);
    await enterWorkspace();
    if (res?.claimedLegacy) {
      showToast('注册成功：已绑定管理员并继承原有本地创作资料');
    } else {
      showToast(l('欢迎加入 Ordo', 'Welcome to Ordo'));
    }
    return res;
  }

  async function loginAccount({ email, password }) {
    const res = await request('/api/auth/login', {
      method: 'POST',
      body: { email, password },
    });
    setSession(res);
    await enterWorkspace();
    const who = res?.user?.displayName || res?.user?.email || '';
    showToast(l(`欢迎回来，${who}`, `Welcome back, ${who}`));
    return res;
  }

  async function loginWithCode({ email, code }) {
    const res = await request('/api/auth/login-code', {
      method: 'POST',
      body: { email, code },
    });
    setSession(res);
    await enterWorkspace();
    const who = res?.user?.displayName || res?.user?.email || '';
    showToast(l(`欢迎回来，${who}`, `Welcome back, ${who}`));
    return res;
  }

  function resetPasswordAccount({ email, code, newPassword }) {
    return request('/api/auth/reset-password', {
      method: 'POST',
      body: { email, code, newPassword },
    });
  }

  async function changePasswordAccount({ currentPassword, newPassword }) {
    const res = await request('/api/auth/change-password', {
      method: 'POST',
      body: { currentPassword, newPassword },
    });
    setSession(res);
    showToast('密码已更新，其余设备已强制退出');
    return res;
  }

  async function logoutAccount(allDevices = false) {
    if (editorDirty.value || metricsDirty.value || profileDirty.value) {
      const ok = await confirmAction({
        title: '有未保存的编辑内容',
        content: '退出登录会清空当前未保存的页面编辑，确定继续退出吗？',
        positiveText: '放弃修改并退出',
        negativeText: '返回保存',
        type: 'warning',
      });
      if (!ok) return false;
    }
    try {
      await request('/api/auth/logout', { method: 'POST', body: { allDevices } });
    } catch { /* 即使网络波动仍清理本地登录态 */ }
    clearSession();
    state.value = null;
    report.value = null;
    selectedId.value = null;
    editorTitle.value = '';
    editorBody.value = '';
    editorBaseline.title = '';
    editorBaseline.body = '';
    metricsDirty.value = false;
    profileDirty.value = false;
    settingsOpen.value = false;
    stopLockPolling();
    stopAiTask();
    aiConnection.invalidate();
    remoteBalanceText.value = '';
    usageLogs.value = [];
    usageLogsSummary.value = null;
    usageLogsError.value = '';
    showToast(allDevices ? '已退出当前账号及所有关联设备' : '已安全退出登录');
    return true;
  }

  async function downloadWorkspaceBackup() {
    const response = await rawFetch('/api/export', { method: 'GET' });
    if (!response.ok) {
      let msg = '备份下载失败，请刷新确认登录状态后重试。';
      try {
        const err = await response.json();
        if (typeof err?.error === 'string') msg = err.error;
      } catch { /* ignore */ }
      throw new Error(msg);
    }
    const text = await response.text();
    const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `solo-workspace-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showToast('已导出个人完整备份 (.json)');
  }

  async function restoreWorkspaceBackup(backupData) {
    const nextState = await request('/api/import-backup', {
      method: 'POST',
      body: backupData,
    });
    state.value = validateState(nextState);
    studioDismissed.value = false;
    allowPublishedView.value = false;
    allowApprovedView.value = false;
    selectedId.value = null;
    syncEditorFromCurrent(true);
    invalidateReport();
    if (page.value === 'report' || page.value === 'diagnose') void loadReport();
    showToast('已从备份恢复工作区数据（原数据已自动备份）');
    return state.value;
  }

  function invalidateReport() {
    report.value = null;
    reportSequence += 1;
    reportLoading.value = false;
  }

  return {
    auth,
    authRequired,
    state,
    report,
    reportLoading,
    reportError,
    busy,
    bootLoading,
    bootError,
    page,
    prefs,
    resolvedDark,
    isEn,
    l,
    statusLabel,
    sidebarCollapsed,
    settingsOpen,
    settingsTab,
    sourcePrefillTitle,
    sourceTab,
    studioTab,
    selectedId,
    allowPublishedView,
    allowApprovedView,
    studioDismissed,
    lastDismissedId,
    pendingRefineInstruction,
    clearStudioView,
    editorTitle,
    editorBody,
    editorBaseline,
    editorDirty,
    currentItem,
    metricsDirty,
    profileDirty,
    metricsSelected,
    toast,
    confirmModal,
    confirmAction,
    resolveConfirm,
    aiConnection,
    connectionView,
    connectionData,
    activeModelLabel,
    aiTask,
    videoReturnRequest,
    videoTaskFinishedSeq,
    registerVideoTask,
    updateVideoTask,
    clearVideoTask,
    returnToActiveAiTask,
    cancelActiveAiTask,
    formatElapsed,
    remoteBalanceText,
    usageLogs,
    usageLogsSummary,
    usageLogsLoading,
    usageLogsError,
    usageLogsFilter,
    loadUsageLogs,
    showToast,
    notify,
    registerNotifier,
    request,
    requestSse,
    streamSseGet,
    writeState,
    applyServerState,
    runAction,
    runAiTask,
    clearStaleLock,
    loadConnectionStatus,
    selectActiveModel,
    syncProviderModels,
    loadRemoteBalance,
    loadReport,
    invalidateReport,
    navigate,
    openItem,
    openStudioWithRefine,
    openSettings,
    closeSettings,
    confirmLeaveEditor,
    saveEditorIfDirty,
    syncEditorFromCurrent,
    pageFromHash,
    boot,
    fetchAuthCaptcha,
    verifyAuthCaptcha,
    sendAuthCode,
    registerAccount,
    loginAccount,
    loginWithCode,
    resetPasswordAccount,
    changePasswordAccount,
    logoutAccount,
    downloadWorkspaceBackup,
    restoreWorkspaceBackup,
  };
}
