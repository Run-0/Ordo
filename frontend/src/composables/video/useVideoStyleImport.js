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
  const styleModalTab = ref('visual');
  const styleImportForm = reactive({ name: '', rawInput: '' });
  const styleVisualForm = reactive({
    editingStyleId: '',
    baseStyleId: '',
    name: '',
    bg0: '#070B14',
    bg1: '#0F172A',
    textPrimary: '#F1EDE4',
    textSecondary: '#94A3B8',
    accent: '#E8B86D',
    tone: 'dark',
    fontTone: 'serif',
    subtitleStyle: 'cinematic_serif',
    atmosphere: {
      vignette: true,
      glow: true,
      halftone: false,
      filmGrain: true,
      scanlines: false,
      paperFiber: false,
    },
  });
  const importedStyle = ref(null);
  const importedAdaptNotes = ref([]);
  const stylePreviewResult = reactive({ previewFrameUrl: '', previewClipUrl: '' });

  function setStyleFileInput(el) { styleFileInputRef.value = el; }
  function triggerStyleFileUpload() { styleFileInputRef.value?.click(); }

  function hydrateVisualFromMeta(meta = {}, name = '', editingId = '') {
    const stops = Array.isArray(meta.bgStops) && meta.bgStops.length >= 2
      ? meta.bgStops
      : ['#070B14', '#0F172A'];
    const atmo = meta.atmosphere && typeof meta.atmosphere === 'object' ? meta.atmosphere : {};
    const atmoEnabled = atmo.enabled !== false && Object.keys(atmo).length > 0;
    styleVisualForm.editingStyleId = editingId || '';
    if (name) styleVisualForm.name = name;
    styleVisualForm.bg0 = String(stops[0] || '#070B14').toUpperCase();
    styleVisualForm.bg1 = String(stops[1] || stops[0] || '#0F172A').toUpperCase();
    styleVisualForm.textPrimary = String(meta.textPrimary || '#F1EDE4').toUpperCase();
    styleVisualForm.textSecondary = String(meta.textSecondary || '#94A3B8').toUpperCase();
    styleVisualForm.accent = String(meta.accent || '#E8B86D').toUpperCase();
    styleVisualForm.tone = meta.tone === 'light' ? 'light' : 'dark';
    styleVisualForm.fontTone = meta.fontTone === 'serif' ? 'serif' : 'sans';
    styleVisualForm.subtitleStyle = String(meta.subtitleStyle || 'cinematic_serif');
    styleVisualForm.atmosphere.vignette = atmoEnabled && atmo.vignette !== false;
    styleVisualForm.atmosphere.glow = atmoEnabled && Boolean(atmo.glow);
    styleVisualForm.atmosphere.halftone = atmoEnabled && Boolean(atmo.halftone);
    styleVisualForm.atmosphere.filmGrain = atmoEnabled && Boolean(atmo.filmGrain);
    styleVisualForm.atmosphere.scanlines = atmoEnabled && Boolean(atmo.scanlines);
    styleVisualForm.atmosphere.paperFiber = atmoEnabled && Boolean(atmo.paperFiber);
  }

  function resetVisualStyleForm() {
    styleVisualForm.editingStyleId = '';
    styleVisualForm.baseStyleId = '';
    styleVisualForm.name = '';
    importedStyle.value = null;
    importedAdaptNotes.value = [];
    stylePreviewResult.previewFrameUrl = '';
    stylePreviewResult.previewClipUrl = '';
    hydrateVisualFromMeta({
      bgStops: ['#070B14', '#0F172A', '#050810'],
      textPrimary: '#F1EDE4',
      textSecondary: '#94A3B8',
      accent: '#E8B86D',
      tone: 'dark',
      fontTone: 'serif',
      subtitleStyle: 'cinematic_serif',
      atmosphere: { enabled: true, vignette: true, glow: true, filmGrain: true },
    }, '', '');
  }

  function applyBaseStylePreset(styleId) {
    styleVisualForm.baseStyleId = styleId || '';
    const base = (styles.value || []).find((st) => st.id === styleId);
    if (!base) return;
    const nextName = styleVisualForm.editingStyleId
      ? styleVisualForm.name
      : `${base.name}·改`.slice(0, 40);
    hydrateVisualFromMeta(base.meta || {}, nextName, styleVisualForm.editingStyleId);
  }

  function startEditCustomStyle(style) {
    if (!style || style.userId == null) return;
    errorMsg.value = '';
    styleVisualForm.baseStyleId = '';
    importedStyle.value = { ...style };
    importedAdaptNotes.value = Array.isArray(style.adaptNotes) ? [...style.adaptNotes] : [];
    stylePreviewResult.previewFrameUrl = style.meta?.previewFrameUrl || '';
    stylePreviewResult.previewClipUrl = style.meta?.previewClipUrl || '';
    hydrateVisualFromMeta(style.meta || {}, style.name || '自定义风格', style.id);
    styleImportForm.name = style.name || '';
    styleImportForm.rawInput = style.rawInput || '';
    styleModalTab.value = 'visual';
    styleModalOpen.value = true;
  }

  function buildVisualMetaPayload() {
    const a = styleVisualForm.atmosphere;
    const anyAtmo = Boolean(a.vignette || a.glow || a.halftone || a.filmGrain || a.scanlines || a.paperFiber);
    return {
      bgStops: [styleVisualForm.bg0, styleVisualForm.bg1, styleVisualForm.bg0],
      textPrimary: styleVisualForm.textPrimary,
      textSecondary: styleVisualForm.textSecondary,
      accent: styleVisualForm.accent,
      tone: styleVisualForm.tone,
      fontTone: styleVisualForm.fontTone,
      subtitleStyle: styleVisualForm.subtitleStyle,
      atmosphere: {
        enabled: anyAtmo,
        vignette: Boolean(a.vignette),
        glow: Boolean(a.glow),
        halftone: Boolean(a.halftone),
        filmGrain: Boolean(a.filmGrain),
        scanlines: Boolean(a.scanlines),
        paperFiber: Boolean(a.paperFiber),
      },
    };
  }

  async function runSaveVisualStyle() {
    if (busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'compile_style';
    const name = String(styleVisualForm.name || '').trim().slice(0, 40) || '我的自定义风格';
    const meta = buildVisualMetaPayload();
    try {
      let res;
      if (styleVisualForm.editingStyleId) {
        res = await wb.request(`/api/video/styles/${styleVisualForm.editingStyleId}`, {
          method: 'PUT',
          body: { name, meta, regenerateMarkdown: true },
        });
      } else {
        res = await wb.request('/api/video/styles/import', {
          method: 'POST',
          body: { name, useLlm: false, meta },
        });
      }
      if (res?.style?.id) {
        importedStyle.value = res.style;
        styleVisualForm.editingStyleId = res.style.id;
        styleVisualForm.name = res.style.name || name;
        const exists = styles.value.some((s) => s.id === res.style.id);
        styles.value = exists
          ? styles.value.map((s) => (s.id === res.style.id ? res.style : s))
          : [res.style, ...styles.value];
      }
      wb.notify?.({ type: 'success', title: styleVisualForm.editingStyleId ? '自定义风格已保存（0 Token）' : '自定义风格已创建' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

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
    resetVisualStyleForm();
    styleModalTab.value = 'visual';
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
      if (res.style?.meta) {
        hydrateVisualFromMeta(res.style.meta, res.style.name || styleImportForm.name, res.style.id);
      }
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
    styleModalTab,
    styleImportForm,
    styleVisualForm,
    importedStyle,
    importedAdaptNotes,
    stylePreviewResult,
    triggerStyleFileUpload,
    onStyleFileSelected,
    applyBaseStylePreset,
    startEditCustomStyle,
    resetVisualStyleForm,
    runSaveVisualStyle,
    runDeleteStyle,
    selectAndCloseStyle,
    openStyleModal,
    runImportStyle,
    saveEditedStyle,
    runPreviewImportedStyle,
    useImportedStyle,
  };
}
