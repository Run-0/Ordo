import { reactive, ref } from 'vue';
import { isCancelledError } from './videoStudioConstants.js';

export function useVideoStyleImport(ctx, { runSwitchProjectStyle }) {
  const {
    wb,
    busy,
    busyAction,
    errorMsg,
    styles,
    activeProjectId,
    activeProject,
    createForm,
    beginSyncVideoProgress,
    endVideoProgress,
  } = ctx;

  const styleFileInputRef = ref(null);
  const styleModalOpen = ref(false);
  const styleImportForm = reactive({ name: '', rawInput: '' });
  const importedStyle = ref(null);
  const importedAdaptNotes = ref([]);
  const stylePreviewResult = reactive({ previewFrameUrl: '', previewClipUrl: '' });

  function setStyleFileInput(el) { styleFileInputRef.value = el; }
  function triggerStyleFileUpload() { styleFileInputRef.value?.click(); }

  async function onStyleFileSelected(event) {
    const file = event.target?.files?.[0];
    if (event.target) event.target.value = '';
    if (!file) return;
    const text = await file.text();
    if (!styleImportForm.name.trim()) {
      styleImportForm.name = file.name.replace(/\.[^.]+$/, '').slice(0, 40);
    }
    styleImportForm.rawInput = text.slice(0, 12000);
  }

  async function runDeleteStyle(styleId) {
    if (!styleId || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'delete_style';
    try {
      await wb.request(`/api/video/styles/${styleId}`, { method: 'DELETE' });
      styles.value = styles.value.filter((s) => s.id !== styleId);
      if (createForm.styleId === styleId) createForm.styleId = '';
      if (importedStyle.value?.id === styleId) importedStyle.value = null;
      wb.notify?.({ type: 'success', title: '自定义风格已删除' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function selectAndCloseStyle(styleId) {
    styleModalOpen.value = false;
    if (activeProject.value) await runSwitchProjectStyle(styleId);
    else createForm.styleId = styleId;
  }

  function openStyleModal() {
    importedStyle.value = null;
    importedAdaptNotes.value = [];
    stylePreviewResult.previewFrameUrl = '';
    stylePreviewResult.previewClipUrl = '';
    styleModalOpen.value = true;
  }

  async function runImportStyle() {
    if (busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'compile_style';
    let signal = null;
    try {
      signal = beginSyncVideoProgress('正在编译自定义风格规范…', {
        label: '视频风格编译',
        projectId: activeProjectId.value || '',
      });
      const res = await wb.request('/api/video/styles/import', {
        method: 'POST',
        body: { name: styleImportForm.name.trim() || '自定义风格', rawInput: styleImportForm.rawInput.trim() },
        signal,
      });
      importedStyle.value = res.style;
      importedAdaptNotes.value = res.adaptNotes || [];
      styles.value = [res.style, ...styles.value.filter((s) => s.id !== res.style.id)];
      wb.notify?.({ type: 'success', title: '风格编译完成' });
    } catch (err) {
      if (isCancelledError(err)) wb.notify?.({ type: 'info', title: '已停止风格编译' });
      else errorMsg.value = err.message;
    } finally {
      endVideoProgress(signal);
      busyAction.value = '';
    }
  }

  async function saveEditedStyle() {
    if (!importedStyle.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'compile_style';
    try {
      const res = await wb.request(`/api/video/styles/${importedStyle.value.id}`, {
        method: 'PUT',
        body: { name: importedStyle.value.name, compiledStyleMarkdown: importedStyle.value.compiledStyleMarkdown },
      });
      importedStyle.value = res.style;
      if (res.style?.id) {
        const exists = styles.value.some((s) => s.id === res.style.id);
        styles.value = exists
          ? styles.value.map((s) => (s.id === res.style.id ? res.style : s))
          : [res.style, ...styles.value];
      }
      wb.notify?.({ type: 'success', title: '风格已更新' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runPreviewImportedStyle() {
    if (!importedStyle.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'preview_style';
    try {
      const res = await wb.request(`/api/video/styles/${importedStyle.value.id}/preview`, { method: 'POST', body: {} });
      stylePreviewResult.previewFrameUrl = res.previewFrameUrl || '';
      stylePreviewResult.previewClipUrl = res.previewClipUrl || '';
      wb.notify?.({ type: 'success', title: '5 秒试妆已生成' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function useImportedStyle() {
    if (importedStyle.value) {
      await selectAndCloseStyle(importedStyle.value.id);
      return;
    }
    styleModalOpen.value = false;
  }

  return {
    setStyleFileInput,
    styleModalOpen,
    styleImportForm,
    importedStyle,
    importedAdaptNotes,
    stylePreviewResult,
    triggerStyleFileUpload,
    onStyleFileSelected,
    runDeleteStyle,
    selectAndCloseStyle,
    openStyleModal,
    runImportStyle,
    saveEditedStyle,
    runPreviewImportedStyle,
    useImportedStyle,
  };
}
