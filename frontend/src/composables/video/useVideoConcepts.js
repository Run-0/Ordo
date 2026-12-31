import { computed, reactive, ref } from 'vue';
import { isCancelledError, normalizeSegmentVisualMode } from './videoStudioConstants.js';

export function useVideoConcepts(ctx) {
  const {
    wb,
    busy,
    busyAction,
    errorMsg,
    projects,
    activeProjectId,
    activeProject,
    scenes,
    activeSceneId,
    studioStep,
    previewTab,
    exportFps,
    importItemId,
    useKnowledgeBase,
    createForm,
    canCreateProject,
    beginSyncVideoProgress,
    endVideoProgress,
  } = ctx;

  const conceptsWorldPreset = ref('nocturne');
  const conceptsVisualBible = ref('');
  const conceptMetaphorsDraft = ref([]);
  const conceptsDirectionHint = ref('');
  const conceptsTargetDurationSec = ref(0);
  const conceptsMeta = reactive({ oneLineThesis: '', ahaMoment: '', version: 1, history: [] });

  const lockedConceptCount = computed(() => conceptMetaphorsDraft.value.filter((m) => Boolean(m?.locked)).length);
  const currentConceptVersion = computed(() => Math.max(1, Number(conceptsMeta.version || 1)));
  const conceptHistoryList = computed(() => (Array.isArray(conceptsMeta.history) ? conceptsMeta.history : []));
  const conceptsDurationChanged = computed(() => {
    if (!activeProject.value || conceptMetaphorsDraft.value.length === 0) return false;
    const stored = Number(activeProject.value?.factBundle?.targetDurationSec || 0);
    return Number(conceptsTargetDurationSec.value || 0) !== stored;
  });
  const conceptsDurationEstimateText = computed(() => {
    const cnt = conceptMetaphorsDraft.value.length;
    if (cnt <= 0) return '';
    const perSec = conceptsTargetDurationSec.value === 30 ? 15 : 18;
    const totalSec = cnt * perSec;
    if (totalSec < 60) return `共 ${cnt} 段 · 预计约 ${totalSec} 秒`;
    const mins = Math.floor(totalSec / 60);
    const rem = totalSec % 60;
    return rem === 0 ? `共 ${cnt} 段 · 预计约 ${mins} 分钟` : `共 ${cnt} 段 · 预计约 ${mins} 分 ${rem} 秒`;
  });

  function syncConceptsFromProject(proj) {
    if (!proj) return;
    conceptsWorldPreset.value = proj.worldPreset || 'nocturne';
    conceptsVisualBible.value = String(proj.factBundle?.visualBible || '');
    conceptsDirectionHint.value = '';
    const storedDur = Number(proj.factBundle?.targetDurationSec || 0);
    conceptsTargetDurationSec.value = [0, 30, 60, 120, 180].includes(storedDur) ? storedDur : 0;
    conceptsMeta.oneLineThesis = String(proj.factBundle?.oneLineThesis || '');
    conceptsMeta.ahaMoment = String(proj.factBundle?.ahaMoment || '');
    conceptsMeta.version = Number(proj.factBundle?.conceptVersion || 1);
    conceptsMeta.history = Array.isArray(proj.factBundle?.conceptHistory) ? proj.factBundle.conceptHistory : [];
    const projFallbackMode = normalizeSegmentVisualMode(proj.factBundle?.visualMode, 'simulation_stage');
    const list = Array.isArray(proj.conceptMetaphors) ? proj.conceptMetaphors : [];
    conceptMetaphorsDraft.value = list.map((m) => ({
      concept: m.concept || '',
      visualMode: normalizeSegmentVisualMode(m.visualMode, projFallbackMode),
      everydayMetaphor: m.everydayMetaphor || '',
      visualAnchor: m.visualAnchor || '',
      whyItClicks: m.whyItClicks || '',
      locked: Boolean(m.locked),
    }));
  }

  function resetConceptsState() {
    conceptsWorldPreset.value = 'nocturne';
    conceptsVisualBible.value = '';
    conceptsDirectionHint.value = '';
    conceptsTargetDurationSec.value = 0;
    conceptMetaphorsDraft.value = [];
    conceptsMeta.oneLineThesis = '';
    conceptsMeta.ahaMoment = '';
    conceptsMeta.version = 1;
    conceptsMeta.history = [];
  }

  function addMetaphor() {
    if (conceptMetaphorsDraft.value.length >= 10) {
      wb.notify?.({ type: 'warning', title: '最多支持 10 个段落（约 3 分钟）' });
      return;
    }
    const projVm = activeProject.value?.factBundle?.visualMode || createForm.visualMode;
    conceptMetaphorsDraft.value.push({
      concept: '',
      visualMode: normalizeSegmentVisualMode(projVm, 'simulation_stage'),
      everydayMetaphor: '',
      visualAnchor: '',
      whyItClicks: '',
      locked: false,
    });
  }

  function removeMetaphor(idx) {
    if (conceptMetaphorsDraft.value.length <= 1) return;
    conceptMetaphorsDraft.value.splice(idx, 1);
  }

  async function createBaseProject() {
    const knowledgeMode = useKnowledgeBase.value ? 'KB' : 'NONE';
    const directionHint = createForm.directionNote.trim();
    const created = await wb.request('/api/video/projects', {
      method: 'POST',
      body: {
        itemId: importItemId.value,
        topic: createForm.topic.trim(),
        referenceText: createForm.referenceText.trim(),
        knowledgeMode,
        styleId: createForm.styleId || '',
        audioMode: createForm.audioMode,
        voiceId: createForm.voiceId || 'zh-CN-XiaoxiaoNeural',
        targetFps: exportFps.value,
        aspectRatio: createForm.aspectRatio || '16:9',
        subtitleStyle: createForm.subtitleStyle || 'cinematic_serif',
        contentTrack: 'auto',
        visualMode: createForm.visualMode,
        targetDurationSec: createForm.targetDurationSec,
        directionHint,
        worldPreset: createForm.styleId ? 'nocturne' : '',
        bgmId: (createForm.audioMode === 'beat_sync' || createForm.audioMode === 'narrated') ? (createForm.bgmId || '') : '',
        bgmBpm: createForm.bgmBpm,
        bgmBeatOffsetMs: createForm.bgmBeatOffsetMs,
      },
    });
    return created.project;
  }

  async function createAndFindConcepts() {
    if (!canCreateProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'concepts';
    let signal = null;
    try {
      const proj = await createBaseProject();
      projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = proj;
      syncConceptsFromProject(proj);
      scenes.value = [];
      studioStep.value = 'concepts';

      signal = beginSyncVideoProgress('正在规划分镜结构…', { label: '视频结构规划', projectId: proj.id });
      const res = await wb.request(`/api/video/projects/${proj.id}/concepts`, {
        method: 'POST',
        body: { knowledgeMode: proj.knowledgeMode, targetDurationSec: createForm.targetDurationSec },
        signal,
      });
      const updated = res.project || proj;
      projects.value = [updated, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = updated;
      syncConceptsFromProject(updated);
      scenes.value = [];
      studioStep.value = 'concepts';
      wb.notify?.({ type: 'success', title: `已规划 ${conceptMetaphorsDraft.value.length} 个段落` });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成，项目已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress(signal);
      busyAction.value = '';
    }
  }

  async function runGenerateConcepts(overrideKnowledgeMode = '') {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'concepts';
    let signal = null;
    try {
      const lockedCards = conceptMetaphorsDraft.value
        .filter((m) => Boolean(m?.locked) && (String(m.concept || '').trim() || String(m.everydayMetaphor || '').trim()))
        .map((m) => ({
          concept: String(m.concept || '').trim(),
          visualMode: String(m.visualMode || 'simulation_stage').trim(),
          everydayMetaphor: String(m.everydayMetaphor || '').trim(),
          visualAnchor: String(m.visualAnchor || '').trim(),
          whyItClicks: String(m.whyItClicks || '').trim(),
        }));
      const currentCards = conceptMetaphorsDraft.value
        .filter((m) => String(m?.concept || '').trim() || String(m?.everydayMetaphor || '').trim())
        .slice(0, 10)
        .map((m) => ({
          concept: String(m.concept || '').trim(),
          visualMode: String(m.visualMode || 'simulation_stage').trim(),
          everydayMetaphor: String(m.everydayMetaphor || '').trim(),
          visualAnchor: String(m.visualAnchor || '').trim(),
          whyItClicks: String(m.whyItClicks || '').trim(),
          locked: Boolean(m.locked),
        }));
      const hint = conceptsDirectionHint.value.trim();
      const currentPlan = hint && currentCards.length > 0
        ? {
            oneLineThesis: String(conceptsMeta.oneLineThesis || '').trim(),
            ahaMoment: String(conceptsMeta.ahaMoment || '').trim(),
            visualBible: String(conceptsVisualBible.value || '').trim(),
            conceptMetaphors: currentCards,
          }
        : null;
      const progressText = hint
        ? (lockedCards.length > 0 ? `保留 ${lockedCards.length} 项，按新方向调整其余段落…` : '正在按新方向调整主线与段落…')
        : (lockedCards.length > 0 ? `保留 ${lockedCards.length} 项，重新规划其余段落…` : '正在重新规划分镜结构…');
      signal = beginSyncVideoProgress(progressText, {
        label: '视频结构规划',
        projectId: activeProject.value.id,
      });
      const effectiveKnowledgeMode = typeof overrideKnowledgeMode === 'string' && overrideKnowledgeMode
        ? overrideKnowledgeMode
        : activeProject.value.knowledgeMode;
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
        method: 'POST',
        body: {
          knowledgeMode: effectiveKnowledgeMode,
          directionHint: hint,
          targetDurationSec: conceptsTargetDurationSec.value,
          lockedMetaphors: lockedCards,
          ...(currentPlan ? { currentPlan } : {}),
        },
        signal,
      });
      if (res.project) {
        activeProject.value = res.project;
        syncConceptsFromProject(res.project);
      }
      conceptsDirectionHint.value = '';
      wb.notify?.({ type: 'success', title: `已生成新规划 v${currentConceptVersion.value}` });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成，原有形象已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress(signal);
      busyAction.value = '';
    }
  }

  async function restoreConceptHistory(historyIndex) {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'save_concepts';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
        method: 'PUT',
        body: { restoreHistoryIndex: historyIndex },
      });
      if (res.project) {
        activeProject.value = res.project;
        syncConceptsFromProject(res.project);
      }
      wb.notify?.({ type: 'success', title: `已切回形象方案 v${currentConceptVersion.value}` });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runSaveConcepts() {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'save_concepts';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
        method: 'PUT',
        body: {
          worldPreset: conceptsWorldPreset.value,
          visualBible: conceptsVisualBible.value.trim(),
          targetDurationSec: conceptsTargetDurationSec.value,
          conceptMetaphors: conceptMetaphorsDraft.value,
        },
      });
      if (res.project) {
        activeProject.value = res.project;
        syncConceptsFromProject(res.project);
      }
      wb.notify?.({ type: 'success', title: '规划已保存' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function confirmConceptsAndStoryboard() {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'storyboard';
    try {
      await wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
        method: 'PUT',
        body: {
          worldPreset: conceptsWorldPreset.value,
          visualBible: conceptsVisualBible.value.trim(),
          targetDurationSec: conceptsTargetDurationSec.value,
          conceptMetaphors: conceptMetaphorsDraft.value,
        },
      });
      const hasDraftCards = conceptMetaphorsDraft.value.length > 0;
      const plannedCount = hasDraftCards ? Math.max(1, Math.min(10, conceptMetaphorsDraft.value.length)) : 0;
      const signal = beginSyncVideoProgress(
        plannedCount > 0 ? `正在调用模型策划 ${plannedCount} 段连续分镜…` : '正在按目标时长调用模型策划连续分镜…',
        { label: '视频分镜策划', projectId: activeProject.value.id },
      );
      const pendingHint = conceptsDirectionHint.value.trim();
      const sb = await wb.request(`/api/video/projects/${activeProject.value.id}/storyboard`, {
        method: 'POST',
        body: {
          knowledgeMode: activeProject.value.knowledgeMode,
          worldPreset: conceptsWorldPreset.value,
          conceptMetaphors: conceptMetaphorsDraft.value,
          targetDurationSec: conceptsTargetDurationSec.value,
          ...(pendingHint ? { directionHint: pendingHint } : {}),
          ...(plannedCount > 0 ? { sceneCount: plannedCount } : {}),
        },
        signal,
      });
      if (pendingHint) conceptsDirectionHint.value = '';
      if (sb.project) {
        activeProject.value = sb.project;
        syncConceptsFromProject(sb.project);
      }
      scenes.value = sb.scenes || [];
      activeSceneId.value = scenes.value[0]?.id || '';
      studioStep.value = 'storyboard';
      previewTab.value = 'scene';
      const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
      wb.notify?.({
        type: warnCount > 0 ? 'warning' : 'success',
        title: warnCount > 0
          ? `连续段落分镜已生成（${scenes.value.length} 段，含 ${warnCount} 条告警）`
          : (scenes.value.length <= 1
            ? '单段分镜已生成，可直接生成预览与导出'
            : `连续段落分镜已生成（${scenes.value.length} 段），请先生成第 1 段样片验收`),
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成分镜，原有内容已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
    }
  }

  async function createAndGenerateStoryboard() {
    if (!canCreateProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'storyboard';
    try {
      const proj = await createBaseProject();
      projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = proj;
      syncConceptsFromProject(proj);
      scenes.value = [];
      studioStep.value = 'concepts';

      const signal = beginSyncVideoProgress('正在调用模型策划分镜剧本…', { label: '视频分镜策划', projectId: proj.id });
      const sb = await wb.request(`/api/video/projects/${proj.id}/storyboard`, {
        method: 'POST',
        body: { knowledgeMode: proj.knowledgeMode, skipConcepts: true, targetDurationSec: createForm.targetDurationSec },
        signal,
      });
      const enrichedProj = sb.project || { ...proj, factBundle: sb.factBundle || proj.factBundle || {}, status: 'STORYBOARD_READY' };
      projects.value = [enrichedProj, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = enrichedProj;
      syncConceptsFromProject(enrichedProj);
      scenes.value = sb.scenes || [];
      activeSceneId.value = scenes.value[0]?.id || '';
      studioStep.value = 'storyboard';
      previewTab.value = 'scene';
      const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
      wb.notify?.({
        type: warnCount > 0 ? 'warning' : 'success',
        title: warnCount > 0
          ? `分镜已生成（${scenes.value.length} 段，含 ${warnCount} 条告警）`
          : `分镜已生成（${scenes.value.length} 段）`,
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成分镜，项目已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
    }
  }

  async function handleStoryboardAction() {
    if (busy.value) return;
    if (!activeProject.value) {
      await createAndGenerateStoryboard();
      return;
    }
    errorMsg.value = '';
    busyAction.value = 'storyboard';
    try {
      const signal = beginSyncVideoProgress('正在重新策划分镜剧本…', { label: '视频分镜策划', projectId: activeProject.value.id });
      const plannedCount = conceptMetaphorsDraft.value.length > 0
        ? Math.max(1, Math.min(10, conceptMetaphorsDraft.value.length))
        : 0;
      const sb = await wb.request(`/api/video/projects/${activeProject.value.id}/storyboard`, {
        method: 'POST',
        body: {
          knowledgeMode: activeProject.value.knowledgeMode,
          worldPreset: conceptsWorldPreset.value || activeProject.value.worldPreset,
          conceptMetaphors: conceptMetaphorsDraft.value,
          targetDurationSec: conceptsTargetDurationSec.value,
          ...(plannedCount > 0 ? { sceneCount: plannedCount } : {}),
        },
        signal,
      });
      if (sb.project) {
        activeProject.value = sb.project;
        syncConceptsFromProject(sb.project);
      }
      scenes.value = sb.scenes || [];
      activeSceneId.value = scenes.value[0]?.id || '';
      studioStep.value = 'storyboard';
      previewTab.value = 'scene';
      const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
      wb.notify?.({
        type: warnCount > 0 ? 'warning' : 'success',
        title: warnCount > 0 ? `分镜已重新生成（含 ${warnCount} 条告警）` : '分镜已重新生成',
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止重分镜，原分镜已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
    }
  }

  return {
    conceptsWorldPreset,
    conceptsVisualBible,
    conceptMetaphorsDraft,
    conceptsDirectionHint,
    conceptsTargetDurationSec,
    conceptsDurationEstimateText,
    conceptsDurationChanged,
    conceptsMeta,
    lockedConceptCount,
    currentConceptVersion,
    conceptHistoryList,
    syncConceptsFromProject,
    resetConceptsState,
    addMetaphor,
    removeMetaphor,
    createBaseProject,
    createAndFindConcepts,
    runGenerateConcepts,
    restoreConceptHistory,
    runSaveConcepts,
    confirmConceptsAndStoryboard,
    createAndGenerateStoryboard,
    handleStoryboardAction,
  };
}
