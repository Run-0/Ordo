import { reactive, ref, computed, watch } from 'vue';
import { getPageTitle, getStatusLabel } from '../i18n/index.js';
import {
  PREFS_KEY,
  loadPrefs,
  applyFontSize,
  applyAppearanceToDocument,
  formatNumber,
  formatRate,
  formatMoney,
  formatDate,
  safeUrl,
  sortNewest,
  arrayBufferToBase64,
  formatElapsed,
} from './workbench/workbenchFormatters.js';
import { useWorkbenchHttp } from './workbench/useWorkbenchHttp.js';
import { useWorkbenchNavigation } from './workbench/useWorkbenchNavigation.js';
import { useWorkbenchAiTasks } from './workbench/useWorkbenchAiTasks.js';
import { useWorkbenchAuthAndBackup } from './workbench/useWorkbenchAuthAndBackup.js';

export {
  formatNumber,
  formatRate,
  formatMoney,
  formatDate,
  safeUrl,
  sortNewest,
  arrayBufferToBase64,
  formatElapsed,
};

export function useWorkbench() {
  const state = ref(null);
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

  const toast = reactive({ message: '', error: false, key: 0 });
  let toastTimer = null;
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

  function validateState(data) {
    if (!data || data.schemaVersion !== 1 || !data.profile || !Array.isArray(data.items) || !Array.isArray(data.sources) || !Array.isArray(data.events)) {
      throw new Error('本地服务返回的数据结构不完整。');
    }
    return data;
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

  let aiTasks = null;
  let navigation = null;

  const http = useWorkbenchHttp({
    getActiveAiSignal: () => aiTasks?.getActiveAiSignal?.() || null,
  });

  async function writeState(path, method, body, options = {}) {
    state.value = validateState(await http.request(path, { method, body }));
    if (options.metricsSelected !== undefined) navigation.metricsSelected.value = options.metricsSelected;
    navigation.syncEditorFromCurrent(Boolean(options.editorRefresh));
    return state.value;
  }

  function applyServerState(nextState, options = {}) {
    state.value = validateState(nextState);
    navigation.syncEditorFromCurrent(Boolean(options.editorRefresh));
    return state.value;
  }

  navigation = useWorkbenchNavigation({
    state,
    busy,
    prefs,
    confirmAction,
    showToast,
    request: http.request,
    writeState,
    getConnectionData: () => aiTasks?.connectionData.value || null,
    loadConnectionStatus: () => aiTasks.loadConnectionStatus(),
    loadRemoteBalance: () => aiTasks.loadRemoteBalance(),
    loadUsageLogs: () => aiTasks.loadUsageLogs(),
  });

  aiTasks = useWorkbenchAiTasks({
    auth: http.auth,
    authHeaders: http.authHeaders,
    tryRefreshSession: http.tryRefreshSession,
    busy,
    request: http.request,
    showToast,
    confirmAction,
    runAction,
    navigate: navigation.navigate,
    onRecoveredTaskFinished: prevPage => {
      if (!state.value) return;
      void (async () => {
        try {
          state.value = validateState(await http.request('/api/state'));
          navigation.syncEditorFromCurrent();
          if (
            prevPage === 'diagnose'
            || prevPage === 'report'
            || navigation.page.value === 'diagnose'
            || navigation.page.value === 'report'
          ) {
            void navigation.loadReport();
          }
          showToast('后台 AI 任务已完成，已为你同步最新结果');
        } catch (err) {
          console.debug('[workbench] state refresh after recovered task failed', err);
        }
      })();
    },
  });

  const authAndBackup = useWorkbenchAuthAndBackup({
    auth: http.auth,
    state,
    busy,
    bootLoading,
    bootError,
    prefs,
    l,
    page: navigation.page,
    editorDirty: navigation.editorDirty,
    metricsDirty: navigation.metricsDirty,
    profileDirty: navigation.profileDirty,
    studioDismissed: navigation.studioDismissed,
    allowPublishedView: navigation.allowPublishedView,
    allowApprovedView: navigation.allowApprovedView,
    selectedId: navigation.selectedId,
    setSession: http.setSession,
    clearSession: http.clearSession,
    tryRefreshSession: http.tryRefreshSession,
    rawFetch: http.rawFetch,
    request: http.request,
    validateState,
    loadConnectionStatus: aiTasks.loadConnectionStatus,
    syncEditorFromCurrent: navigation.syncEditorFromCurrent,
    loadReport: navigation.loadReport,
    invalidateReport: navigation.invalidateReport,
    confirmAction,
    showToast,
    resetNavigationOnLogout: navigation.resetNavigationOnLogout,
    resetAiStateOnLogout: aiTasks.resetAiStateOnLogout,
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
      document.title = `${getPageTitle(navigation.page.value, prefs.locale)} · Ordo`;
    }
    try {
      window.localStorage.setItem(PREFS_KEY, JSON.stringify({ ...prefs }));
    } catch (err) {
      console.debug('[workbench] localStorage persist skipped', err);
    }
  });
  watch(sidebarCollapsed, value => {
    prefs.lastSidebarCollapsed = value;
  });

  return {
    auth: http.auth,
    authRequired: http.authRequired,
    state,
    report: navigation.report,
    reportLoading: navigation.reportLoading,
    reportError: navigation.reportError,
    busy,
    bootLoading,
    bootError,
    page: navigation.page,
    prefs,
    resolvedDark,
    isEn,
    l,
    statusLabel,
    sidebarCollapsed,
    settingsOpen: navigation.settingsOpen,
    settingsTab: navigation.settingsTab,
    sourcePrefillTitle: navigation.sourcePrefillTitle,
    sourceTab: navigation.sourceTab,
    studioTab: navigation.studioTab,
    selectedId: navigation.selectedId,
    allowPublishedView: navigation.allowPublishedView,
    allowApprovedView: navigation.allowApprovedView,
    studioDismissed: navigation.studioDismissed,
    lastDismissedId: navigation.lastDismissedId,
    pendingRefineInstruction: navigation.pendingRefineInstruction,
    clearStudioView: navigation.clearStudioView,
    editorTitle: navigation.editorTitle,
    editorBody: navigation.editorBody,
    editorBaseline: navigation.editorBaseline,
    editorDirty: navigation.editorDirty,
    currentItem: navigation.currentItem,
    metricsDirty: navigation.metricsDirty,
    profileDirty: navigation.profileDirty,
    metricsSelected: navigation.metricsSelected,
    toast,
    confirmModal,
    confirmAction,
    resolveConfirm,
    aiConnection: aiTasks.aiConnection,
    connectionView: aiTasks.connectionView,
    connectionData: aiTasks.connectionData,
    activeModelLabel: aiTasks.activeModelLabel,
    aiTask: aiTasks.aiTask,
    videoReturnRequest: aiTasks.videoReturnRequest,
    videoTaskFinishedSeq: aiTasks.videoTaskFinishedSeq,
    registerVideoTask: aiTasks.registerVideoTask,
    updateVideoTask: aiTasks.updateVideoTask,
    clearVideoTask: aiTasks.clearVideoTask,
    returnToActiveAiTask: aiTasks.returnToActiveAiTask,
    cancelActiveAiTask: aiTasks.cancelActiveAiTask,
    formatElapsed,
    remoteBalanceText: aiTasks.remoteBalanceText,
    usageLogs: aiTasks.usageLogs,
    usageLogsSummary: aiTasks.usageLogsSummary,
    usageLogsLoading: aiTasks.usageLogsLoading,
    usageLogsError: aiTasks.usageLogsError,
    usageLogsFilter: aiTasks.usageLogsFilter,
    loadUsageLogs: aiTasks.loadUsageLogs,
    showToast,
    notify,
    registerNotifier,
    request: http.request,
    requestSse: http.requestSse,
    streamSseGet: http.streamSseGet,
    writeState,
    applyServerState,
    runAction,
    runAiTask: aiTasks.runAiTask,
    clearStaleLock: aiTasks.clearStaleLock,
    loadConnectionStatus: aiTasks.loadConnectionStatus,
    selectActiveModel: aiTasks.selectActiveModel,
    syncProviderModels: aiTasks.syncProviderModels,
    loadRemoteBalance: aiTasks.loadRemoteBalance,
    loadReport: navigation.loadReport,
    invalidateReport: navigation.invalidateReport,
    navigate: navigation.navigate,
    openItem: navigation.openItem,
    openStudioWithRefine: navigation.openStudioWithRefine,
    openSettings: navigation.openSettings,
    closeSettings: navigation.closeSettings,
    confirmLeaveEditor: navigation.confirmLeaveEditor,
    saveEditorIfDirty: navigation.saveEditorIfDirty,
    syncEditorFromCurrent: navigation.syncEditorFromCurrent,
    pageFromHash: navigation.pageFromHash,
    boot: authAndBackup.boot,
    fetchAuthCaptcha: authAndBackup.fetchAuthCaptcha,
    verifyAuthCaptcha: authAndBackup.verifyAuthCaptcha,
    sendAuthCode: authAndBackup.sendAuthCode,
    registerAccount: authAndBackup.registerAccount,
    loginAccount: authAndBackup.loginAccount,
    loginWithCode: authAndBackup.loginWithCode,
    resetPasswordAccount: authAndBackup.resetPasswordAccount,
    changePasswordAccount: authAndBackup.changePasswordAccount,
    logoutAccount: authAndBackup.logoutAccount,
    downloadWorkspaceBackup: authAndBackup.downloadWorkspaceBackup,
    restoreWorkspaceBackup: authAndBackup.restoreWorkspaceBackup,
  };
}
