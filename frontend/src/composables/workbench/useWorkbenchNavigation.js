import { reactive, ref, computed } from 'vue';
import { PAGE_NAMES } from '../../theme.js';
import { getPageTitle } from '../../i18n/index.js';
import { sortNewest } from './workbenchFormatters.js';

export function useWorkbenchNavigation({
  state,
  busy,
  prefs,
  confirmAction,
  showToast,
  request,
  writeState,
  getConnectionData,
  loadConnectionStatus,
  loadRemoteBalance,
  loadUsageLogs,
}) {
  const report = ref(null);
  const reportLoading = ref(false);
  const reportError = ref('');
  let reportSequence = 0;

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

  const currentItem = computed(() => state.value?.items?.find(item => item.id === selectedId.value) || null);

  const editorDirty = computed(() => {
    const item = currentItem.value;
    if (!item || item.status === 'published') return false;
    return editorTitle.value !== editorBaseline.title || editorBody.value !== editorBaseline.body;
  });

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

  function invalidateReport() {
    report.value = null;
    reportSequence += 1;
    reportLoading.value = false;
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
      if (!busy.value && !getConnectionData()) void loadConnectionStatus();
    }
    if (targetPage === 'video' && state.value && !busy.value && !getConnectionData()) {
      void loadConnectionStatus();
    }
    if ((targetPage === 'report' || targetPage === 'diagnose') && state.value) {
      if (!report.value && !reportLoading.value) loadReport();
      if (!busy.value && !getConnectionData()) void loadConnectionStatus();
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

  function resetNavigationOnLogout() {
    report.value = null;
    selectedId.value = null;
    editorTitle.value = '';
    editorBody.value = '';
    editorBaseline.title = '';
    editorBaseline.body = '';
    metricsDirty.value = false;
    profileDirty.value = false;
    settingsOpen.value = false;
  }

  return {
    report,
    reportLoading,
    reportError,
    page,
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
    editorTitle,
    editorBody,
    editorBaseline,
    editorDirty,
    currentItem,
    metricsDirty,
    profileDirty,
    metricsSelected,
    syncEditorFromCurrent,
    clearStudioView,
    loadReport,
    invalidateReport,
    openSettings,
    closeSettings,
    pageFromHash,
    confirmLeaveEditor,
    navigate,
    openItem,
    openStudioWithRefine,
    saveEditorIfDirty,
    resetNavigationOnLogout,
  };
}
