import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue';
import {
  aspectRatioOptions,
  audioModeOptions,
  cameraPresetOptions,
  cueTransitionOptions,
  extractStartSecFromInstruction,
  formatCueRange,
  formatCueTag,
  formatDrawMode,
  formatPlainQcText,
  formatSceneStatus,
  formatShortTime,
  formatShotType,
  getStyleSwatchAccent,
  getStyleSwatchBg,
  getStyleSwatchCard,
  getStyleSwatchInk,
  isCancelledError,
  segmentVisualModeOptions,
  subtitleStyleOptions,
  targetDurationOptions,
  triggerFileDownload,
  visualModeOptions,
  voicePresetOptions,
} from './video/videoStudioConstants.js';
import { useVideoJobRunner } from './video/useVideoJobRunner.js';
import { useVideoConcepts } from './video/useVideoConcepts.js';
import { useVideoSceneEditor } from './video/useVideoSceneEditor.js';
import { useVideoAssetsAndExport } from './video/useVideoAssetsAndExport.js';
import { useVideoAudioPreview, FALLBACK_BUILTIN_BGMS } from './video/useVideoAudioPreview.js';

export function useVideoStudio(wb) {
  const busyAction = ref('');
  const busy = computed(() => Boolean(busyAction.value));
  const errorMsg = ref('');
  const lastFailedAction = ref('');

  const styles = ref([]);
  const bgmTracks = ref([]);
  const voicePresets = ref([...voicePresetOptions]);
  const knowledgeSourceCount = ref(0);
  const projects = ref([]);
  const activeProjectId = ref(null);
  const activeProject = ref(null);
  const scenes = ref([]);
  const activeSceneId = ref('');
  const studioStep = ref('concepts');
  const previewTab = ref('scene');
  const sheetViewMode = ref('subtitled');
  const inspectorTab = ref('tweak');
  const settingsDrawerOpen = ref(false);
  const visualBibleExpanded = ref(false);
  const exportFps = ref(60);
  const importItemId = ref(null);
  const selectedVlmKey = ref('');

  const useKnowledgeBase = ref(false);
  const createForm = reactive({
    aspectRatio: '16:9',
    subtitleStyle: 'cinematic_serif',
    contentTrack: 'auto',
    visualMode: 'auto',
    targetDurationSec: 0,
    directionNote: '',
    topic: '',
    referenceText: '',
    styleId: '',
    audioMode: 'cinema_sfx',
    voiceId: 'zh-CN-XiaoxiaoNeural',
    bgmId: '',
    bgmBpm: 120,
    bgmBeatOffsetMs: 0,
  });

  const isPortraitVideo = computed(() => (activeProject.value?.aspectRatio || '16:9') === '9:16');
  const isLandscapeCinema = computed(() => !isPortraitVideo.value);
  const activeSubtitleStyle = computed(() => activeProject.value?.factBundle?.subtitleStyle || 'cinematic_serif');
  const activeScene = computed(() => scenes.value.find((s) => s.id === activeSceneId.value) || scenes.value[0] || null);
  const firstSceneHasPreview = computed(() => Boolean(scenes.value[0]?.previewClipUrl));
  const activeVisualBible = computed(() => String(activeProject.value?.factBundle?.visualBible || '').trim());
  const activePilotStyleAnchor = computed(() => String(activeProject.value?.factBundle?.pilotStyleAnchor || '').trim());
  const customStyles = computed(() => styles.value.filter((s) => s.userId != null));
  const activeStyleName = computed(() => {
    const sid = activeProject.value?.styleId;
    if (!sid) return '';
    return styles.value.find((s) => s.id === sid)?.name || '';
  });

  const kbEvidenceGrade = computed(() => {
    if (activeProject.value?.knowledgeMode !== 'KB') return '';
    return String(activeProject.value?.factBundle?.evidenceGrade || '').trim().toLowerCase();
  });

  const kbEvidenceWarnings = computed(() => {
    if (activeProject.value?.knowledgeMode !== 'KB') return [];
    const list = activeProject.value?.factBundle?.warnings;
    return Array.isArray(list) ? list.map((w) => String(w || '').trim()).filter(Boolean) : [];
  });

  const kbCitations = computed(() => {
    if (activeProject.value?.knowledgeMode !== 'KB') return [];
    const facts = activeProject.value?.factBundle?.facts;
    if (!Array.isArray(facts) || !facts.length) return [];
    const byTitle = new Map();
    for (const f of facts) {
      const title = String(f?.citation || '').trim();
      if (!title) continue;
      if (!byTitle.has(title)) byTitle.set(title, { title, claims: [] });
      const claim = String(f?.claim || '').trim();
      if (claim && byTitle.get(title).claims.length < 3) byTitle.get(title).claims.push(claim);
    }
    return Array.from(byTitle.values());
  });

  const kbBlocked = computed(() => useKnowledgeBase.value && knowledgeSourceCount.value === 0);
  const canCreateProject = computed(() => !kbBlocked.value && createForm.topic.trim().length > 0);
  const articleOptions = computed(() =>
    (wb.state?.items || []).map((it) => ({ label: it.title || it.id, value: it.id })),
  );
  const projectSelectOptions = computed(() =>
    projects.value.map((p) => ({ label: `${p.aspectRatio === '9:16' ? '[9:16] ' : ''}${p.title || p.topic}`, value: p.id })),
  );
  const styleSelectOptions = computed(() => [
    { label: 'AI 自动匹配', value: '' },
    ...styles.value.map((s) => ({ label: s.name, value: s.id })),
  ]);
  const bgmSelectOptions = computed(() => {
    const source = bgmTracks.value.length ? bgmTracks.value : FALLBACK_BUILTIN_BGMS;
    return source.map((b) => ({ label: `${b.name} (${b.bpm} BPM)`, value: b.id }));
  });
  const narratedBgmSelectOptions = computed(() => [
    { label: '无配乐（人声 + 微弱氛围音）', value: '' },
    ...bgmSelectOptions.value,
  ]);
  const fullPreviewVideoUrl = computed(() =>
    activeProject.value?.outputVideoUrl || activeProject.value?.previewVideoUrl || '',
  );
  const allScenesHavePreview = computed(() =>
    scenes.value.length > 0 && scenes.value.every((s) => Boolean(s.previewClipUrl || s.renderedClipUrl)),
  );
  const exportDropdownOptions = computed(() => [
    { label: '导出 1080p 60fps MP4', key: 'export_60' },
    { label: '导出 1080p 30fps MP4', key: 'export_30' },
    { label: '导出纯静音 MP4', key: 'export_silent_30' },
    { label: '导出无字幕纯静音 MP4', key: 'export_silent_nosub_30' },
    { type: 'divider', key: 'd1' },
    { label: '下载成片 MP4', key: 'download_mp4', disabled: !activeProject.value?.outputVideoUrl },
    { label: '下载字幕 SRT', key: 'download_srt', disabled: !activeProject.value?.outputSrtUrl },
  ]);

  const vlmSelectOptions = computed(() => {
    const base = [{ label: '关闭', value: '' }];
    const list = wb.connectionData?.value?.providers;
    if (!Array.isArray(list)) return base;
    const groups = list
      .filter((p) => p.hasKey)
      .map((p) => {
        const models = Array.isArray(p.visibleModels)
          ? p.visibleModels
          : (Array.isArray(p.selectedModels) ? p.selectedModels : (Array.isArray(p.models) ? p.models : []));
        return {
          type: 'group',
          label: p.name,
          key: `vlm-${p.id}`,
          children: models.map((m) => ({ label: `VLM · ${p.name} / ${m}`, value: `${p.id}::${m}` })),
        };
      })
      .filter((g) => g.children.length > 0);
    return [...base, ...groups];
  });

  watch(vlmSelectOptions, (opts) => {
    if (!selectedVlmKey.value) return;
    const valid = new Set();
    for (const item of opts || []) {
      if (Array.isArray(item?.children)) {
        item.children.forEach((child) => { if (child?.value) valid.add(child.value); });
      } else if (item?.value !== undefined) {
        valid.add(item.value);
      }
    }
    if (!valid.has(selectedVlmKey.value)) selectedVlmKey.value = '';
  });

  function buildVlmBodyFields() {
    const raw = String(selectedVlmKey.value || '').trim();
    const sep = raw.indexOf('::');
    if (sep <= 0) return {};
    return { vlmProviderId: raw.slice(0, sep), vlmModel: raw.slice(sep + 2) };
  }

  function clearErrorState() {
    errorMsg.value = '';
    lastFailedAction.value = '';
  }

  const sharedCtx = {
    wb,
    busyAction,
    busy,
    errorMsg,
    lastFailedAction,
    clearErrorState,
    styles,
    bgmTracks,
    knowledgeSourceCount,
    projects,
    activeProjectId,
    activeProject,
    scenes,
    activeSceneId,
    activeScene,
    studioStep,
    previewTab,
    sheetViewMode,
    inspectorTab,
    settingsDrawerOpen,
    visualBibleExpanded,
    exportFps,
    importItemId,
    selectedVlmKey,
    useKnowledgeBase,
    createForm,
    canCreateProject,
    buildVlmBodyFields,
    loadProjectDetail: (...args) => loadProjectDetail(...args),
    startNewProject: () => startNewProject(),
  };

  const jobRunner = useVideoJobRunner(sharedCtx);
  Object.assign(sharedCtx, jobRunner);

  const concepts = useVideoConcepts(sharedCtx);
  const sceneEditor = useVideoSceneEditor(sharedCtx);
  const assetsExport = useVideoAssetsAndExport(sharedCtx);
  const audioPreview = useVideoAudioPreview({ wb, bgmTracks });

  const errorRecoveryActions = computed(() => {
    const msg = String(errorMsg.value || '');
    if (!msg) return [];
    const actions = [];
    const hasCode = Boolean(activeScene.value?.codeContent);
    const isRenderTimeout = /渲染超时|熔断|SLOW_FRAME_PERF|单帧绘制耗时|渲染服务暂时不可用/i.test(msg);
    const isCodeOrPatchFail = /补丁|运行期错误|JS 执行失败|上下文超出|64KB/i.test(msg);
    const isBudgetCap = /每日防刷上限|DAILY_LIMIT_REACHED/i.test(msg);
    const isKbMiss = /知识库未命中|EMPTY_KNOWLEDGE_BASE|无可用资料或未命中|知识库资料为\s*0/i.test(msg);

    if (isKbMiss) {
      actions.push({ key: 'switch_to_standalone', label: '改用独立创作并重新规划', primary: true });
      actions.push({ key: 'goto_sources', label: '去知识库补充资料', primary: false });
    }
    if (isBudgetCap) actions.push({ key: 'open_ai_settings', label: '去系统设置调整预算', primary: true });
    if (isRenderTimeout && hasCode) {
      actions.push({ key: 'optimize_perf', label: '精简绘制开销', primary: true });
      actions.push({ key: 'preview_15fps', label: '快速预览 (15fps)', primary: false });
    }
    if (isCodeOrPatchFail && activeScene.value) actions.push({ key: 'full_rewrite', label: '改用整段重写', primary: true });
    if (lastFailedAction.value === 'gen_all' && activeProject.value) {
      actions.push({ key: 'resume_all', label: '从失败段断点续跑', primary: true });
    } else if (lastFailedAction.value === 'partial_edit' && sceneEditor.canSubmitPartialEdit.value && !isRenderTimeout && !isBudgetCap) {
      actions.push({ key: 'retry_partial', label: '重试本次微调', primary: !isCodeOrPatchFail });
    } else if (lastFailedAction.value === 'scene_regen' && activeScene.value && !isCodeOrPatchFail && !isBudgetCap) {
      actions.push({ key: 'full_rewrite', label: '重试生成本段', primary: true });
    }
    if (activeScene.value?.codeHistory?.length) actions.push({ key: 'rollback_prev', label: '回退上一版', primary: false });
    return actions.slice(0, 4);
  });

  async function runRecoveryAction(actionKey) {
    if (actionKey === 'switch_to_standalone') {
      const prevTopic = activeProject.value?.topic || createForm.topic;
      const prevRef = activeProject.value?.referenceText || createForm.referenceText;
      clearErrorState();
      useKnowledgeBase.value = false;
      if (!activeProject.value || (concepts.conceptMetaphorsDraft.value.length === 0 && scenes.value.length === 0)) {
        startNewProject();
        if (prevTopic) createForm.topic = prevTopic;
        if (prevRef) createForm.referenceText = prevRef;
        await concepts.createAndFindConcepts();
      } else {
        await concepts.runGenerateConcepts('NONE');
      }
      return;
    }
    if (actionKey === 'goto_sources') {
      clearErrorState();
      if (typeof wb.setPage === 'function') wb.setPage('sources');
      else if (wb.page && 'value' in wb.page) wb.page.value = 'sources';
      return;
    }
    if (actionKey === 'open_ai_settings') wb.openSettings?.('ai');
    else if (actionKey === 'open_settings') settingsDrawerOpen.value = true;
    else if (actionKey === 'optimize_perf') await sceneEditor.runOptimizeScenePerformance();
    else if (actionKey === 'preview_15fps') await sceneEditor.runPreviewSceneOnly(15);
    else if (actionKey === 'full_rewrite') await sceneEditor.runRegenerateSceneCode(false);
    else if (actionKey === 'resume_all') await assetsExport.runGenerateAllScenes();
    else if (actionKey === 'retry_partial') await sceneEditor.runRegenerateSceneCode(true);
    else if (actionKey === 'rollback_prev') await sceneEditor.runRollbackSceneCode(0);
  }

  function onImportArticle(itemId) {
    importItemId.value = itemId;
    const item = (wb.state?.items || []).find((x) => x.id === itemId);
    if (!item) return;
    createForm.topic = item.title || '';
    createForm.referenceText = (item.body || '').slice(0, 2000);
  }

  function startNewProject() {
    activeProjectId.value = null;
    activeProject.value = null;
    scenes.value = [];
    activeSceneId.value = '';
    studioStep.value = 'concepts';
    previewTab.value = 'scene';
    sheetViewMode.value = 'subtitled';
    inspectorTab.value = 'tweak';
    visualBibleExpanded.value = false;
    exportFps.value = 60;
    sceneEditor.resetSceneEditorState();
    concepts.resetConceptsState();
    errorMsg.value = '';
  }

  function onProjectSelect(projectId) {
    if (!projectId) {
      startNewProject();
      return;
    }
    loadProjectDetail(projectId);
  }

  function focusStoryboardStep() {
    studioStep.value = 'storyboard';
    previewTab.value = 'scene';
  }

  function focusFirstSample() {
    studioStep.value = 'sample';
    previewTab.value = 'scene';
    if (scenes.value[0]) activeSceneId.value = scenes.value[0].id;
  }

  function openFullPreviewTab() {
    studioStep.value = 'export';
    previewTab.value = 'full';
  }

  let detailReqSeq = 0;

  async function loadProjectDetail(projectId, { preserveError = false, targetSceneId = '' } = {}) {
    if (!projectId) return;
    const reqSeq = ++detailReqSeq;
    if (!preserveError) errorMsg.value = '';
    try {
      const data = await wb.request(`/api/video/projects/${projectId}`);
      if (reqSeq !== detailReqSeq) return;
      activeProjectId.value = projectId;
      activeProject.value = data.project;
      concepts.syncConceptsFromProject(data.project);
      scenes.value = data.scenes || [];
      const matchedTarget = targetSceneId && scenes.value.some((s) => s.id === targetSceneId);
      activeSceneId.value = matchedTarget ? targetSceneId : (scenes.value[0]?.id || '');
      exportFps.value = data.project?.targetFps === 30 ? 30 : 60;
      const hasFullVideo = Boolean(data.project?.outputVideoUrl || data.project?.previewVideoUrl);
      if (scenes.value.length === 0) studioStep.value = 'concepts';
      else if (hasFullVideo) studioStep.value = 'export';
      else if (Boolean(scenes.value[0]?.previewClipUrl)) studioStep.value = 'sample';
      else studioStep.value = 'storyboard';
      if (matchedTarget && (studioStep.value === 'concepts' || studioStep.value === 'storyboard')) {
        studioStep.value = 'sample';
      }
      previewTab.value = (matchedTarget || !hasFullVideo) ? 'scene' : 'full';
    } catch (err) {
      if (reqSeq !== detailReqSeq) return;
      errorMsg.value = err.message;
    }
  }

  async function bootstrapVideoStudio() {
    if (wb.authRequired?.value) return;
    try {
      const [stRes, bgmRes, voiceRes, projRes, activeRes] = await Promise.all([
        wb.request('/api/video/styles').catch(() => ({ styles: [], knowledgeSourceCount: 0 })),
        wb.request('/api/video/bgm').catch(() => ({ tracks: [] })),
        wb.request('/api/tts/voices').catch(() => ({ voices: [] })),
        wb.request('/api/video/projects').catch(() => ({ projects: [], knowledgeSourceCount: 0 })),
        wb.request('/api/video/jobs/active').catch(() => ({ activeJob: null })),
      ]);
      styles.value = stRes.styles || [];
      knowledgeSourceCount.value = Number(stRes.knowledgeSourceCount ?? projRes.knowledgeSourceCount ?? 0);
      bgmTracks.value = bgmRes.tracks || [];
      if (Array.isArray(voiceRes?.voices) && voiceRes.voices.length) {
        voicePresets.value = voiceRes.voices
          .filter((v) => v && v.id)
          .map((v) => ({
            value: String(v.id),
            label: String(v.label || v.id),
            category: String(v.category || 'mandarin'),
            hint: String(v.hint || ''),
          }));
      }
      projects.value = projRes.projects || [];
      if (createForm.audioMode === 'beat_sync' && !createForm.bgmId && bgmTracks.value.length) {
        createForm.bgmId = bgmTracks.value[0].id;
        assetsExport.onBgmChange(createForm.bgmId);
      }
      if (activeRes?.activeJob?.id) {
        void jobRunner.resumeRecoveredVideoJob(activeRes.activeJob, { focusTarget: false });
      }
    } catch (err) {
      errorMsg.value = err.message;
    }
  }

  watch(
    () => [wb.auth?.user?.id, wb.page?.value],
    ([uid, page]) => {
      if (uid && page === 'video') bootstrapVideoStudio();
    },
  );

  watch(() => wb.videoReturnRequest?.value, async (req) => {
    if (!req) return;
    if (req.projectId && activeProjectId.value !== req.projectId) {
      await loadProjectDetail(req.projectId, { preserveError: true, targetSceneId: req.sceneId || '' });
    } else if (req.sceneId && activeSceneId.value !== req.sceneId && scenes.value.some((s) => s.id === req.sceneId)) {
      activeSceneId.value = req.sceneId;
      if (studioStep.value === 'concepts' || studioStep.value === 'storyboard') studioStep.value = 'sample';
      previewTab.value = 'scene';
    }
    if (req.jobId && !jobRunner.jobProgress.active) {
      try {
        const snap = await wb.request(`/api/video/jobs/${encodeURIComponent(req.jobId)}`);
        const job = snap?.job;
        if (job && !['DONE', 'FAILED', 'CANCELLED'].includes(job.status)) {
          void jobRunner.resumeRecoveredVideoJob(
            { ...job, taskLabel: req.label || job.taskLabel || '视频制作任务' },
            { focusTarget: false },
          );
        }
      } catch { /* ignore */ }
    }
  });

  watch(() => wb.videoTaskFinishedSeq?.value, async (seq, prev) => {
    if (!seq || seq === prev) return;
    try {
      const projRes = await wb.request('/api/video/projects').catch(() => null);
      if (projRes?.projects) projects.value = projRes.projects;
      if (activeProjectId.value) {
        await loadProjectDetail(activeProjectId.value, { preserveError: true, targetSceneId: activeSceneId.value });
      }
    } catch { /* ignore */ }
  });

  onMounted(() => {
    bootstrapVideoStudio();
  });

  onUnmounted(() => {
    detailReqSeq += 1;
    jobRunner.abortLocalTracking();
    audioPreview.disposeAudioPreview();
  });

  return reactive({
    ...jobRunner,
    ...concepts,
    ...sceneEditor,
    ...assetsExport,
    ...audioPreview,
    busyAction,
    busy,
    errorMsg,
    lastFailedAction,
    styles,
    bgmTracks,
    knowledgeSourceCount,
    projects,
    activeProjectId,
    activeProject,
    scenes,
    activeSceneId,
    studioStep,
    previewTab,
    sheetViewMode,
    inspectorTab,
    settingsDrawerOpen,
    visualBibleExpanded,
    exportFps,
    importItemId,
    selectedVlmKey,
    useKnowledgeBase,
    createForm,
    aspectRatioOptions,
    subtitleStyleOptions,
    audioModeOptions,
    voicePresetOptions: voicePresets,
    cameraPresetOptions,
    cueTransitionOptions,
    segmentVisualModeOptions,
    visualModeOptions,
    targetDurationOptions,
    getStyleSwatchBg,
    getStyleSwatchCard,
    getStyleSwatchInk,
    getStyleSwatchAccent,
    isPortraitVideo,
    isLandscapeCinema,
    activeSubtitleStyle,
    activeScene,
    firstSceneHasPreview,
    activeVisualBible,
    activePilotStyleAnchor,
    customStyles,
    activeStyleName,
    kbEvidenceGrade,
    kbEvidenceWarnings,
    kbCitations,
    vlmSelectOptions,
    buildVlmBodyFields,
    errorRecoveryActions,
    clearErrorState,
    formatShortTime,
    isCancelledError,
    formatPlainQcText,
    kbBlocked,
    canCreateProject,
    articleOptions,
    projectSelectOptions,
    styleSelectOptions,
    bgmSelectOptions,
    narratedBgmSelectOptions,
    fullPreviewVideoUrl,
    allScenesHavePreview,
    exportDropdownOptions,
    formatShotType,
    formatDrawMode,
    formatCueRange,
    formatCueTag,
    formatSceneStatus,
    bootstrapVideoStudio,
    onImportArticle,
    onProjectSelect,
    startNewProject,
    focusStoryboardStep,
    focusFirstSample,
    openFullPreviewTab,
    loadProjectDetail,
    extractStartSecFromInstruction,
    runRecoveryAction,
    triggerFileDownload,
  });
}
