import { ref } from 'vue';
import { extractStartSecFromInstruction, isCancelledError } from './videoStudioConstants.js';
import { useVideoSceneCuesAndQc } from './useVideoSceneCuesAndQc.js';

export function useVideoSceneEditor(ctx) {
  const {
    wb,
    busy,
    busyAction,
    errorMsg,
    lastFailedAction,
    clearErrorState,
    activeProject,
    scenes,
    activeScene,
    previewTab,
    inspectorTab,
    selectedVlmKey,
    buildVlmBodyFields,
    beginSyncVideoProgress,
    endVideoProgress,
    awaitVideoJob,
  } = ctx;

  const cuesAndQc = useVideoSceneCuesAndQc(ctx);
  const {
    previewingHistoryIndex,
    selectedCueIndices,
    pendingSeekSec,
    sceneEdit,
    rewriteInstruction,
    qcDiagExpanded,
    selectedQcDiagIds,
    hasContactSheet,
    activeQcDiagItems,
    selectedCueItems,
    composedEditInstruction,
    clearSelectedCues,
    directTextEntries,
    directFindText,
    directReplaceText,
    directFindMatchCount,
    directLayoutDraft,
    directLayoutDirty,
    directCameraDraft,
    directCameraDirty,
    hasDirectTweakChanges,
    syncDirectTweakDraftFromScene,
  } = cuesAndQc;

  const vlmRefineModalOpen = ref(false);
  const vlmRefineFocusInput = ref('');

  async function saveActiveScene() {
    if (!activeScene.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'save_scene';
    try {
      const body = {
        badge: sceneEdit.badge,
        keyword: sceneEdit.keyword,
        narration: sceneEdit.subtitles.length
          ? sceneEdit.subtitles.map((s) => s.text).filter(Boolean).join(' ')
          : sceneEdit.narration,
        visualIntent: sceneEdit.visualIntent,
        drawMode: sceneEdit.drawMode,
      };
      if (sceneEdit.subtitles.length) body.subtitles = sceneEdit.subtitles;
      const hadGeneratedCode = Boolean(activeScene.value?.codeContent);
      const res = await wb.request(`/api/video/scenes/${activeScene.value.id}`, { method: 'PUT', body });
      const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
      if (idx >= 0) scenes.value[idx] = res.scene;
      if (res.timingWarning) {
        wb.notify?.({ type: 'warning', title: res.timingWarning });
      } else if (hadGeneratedCode) {
        wb.notify?.({
          type: 'success',
          title: '分镜修改已保存；旧预览保留供对照，可点「立即重画本段」或在全片生成/导出时自动更新',
        });
      } else {
        wb.notify?.({ type: 'success', title: '分镜修改已保存' });
      }
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runRegenerateSceneCode(preserveExistingCode = true, instructionOverride = null, extraOpts = {}) {
    if (!activeScene.value || !activeProject.value || busy.value) return;
    const projectId = activeProject.value.id;
    const sceneId = activeScene.value.id;
    clearErrorState();
    busyAction.value = 'scene_code';
    const ins = instructionOverride !== null
      ? String(instructionOverride).trim()
      : (preserveExistingCode ? composedEditInstruction.value.trim() : rewriteInstruction.value.trim());
    const focusSec = preserveExistingCode
      ? (selectedCueItems.value.length ? selectedCueItems.value[0].startSec : extractStartSecFromInstruction(ins))
      : null;
    const lockedCueIndices = preserveExistingCode
      ? [...new Set(selectedCueIndices.value.filter((i) => Number.isInteger(i) && i >= 0))].sort((a, b) => a - b)
      : [];
    let succeeded = false;
    try {
      const res = await wb.request(`/api/video/scenes/${sceneId}/regenerate-code`, {
        method: 'POST',
        body: {
          instruction: ins,
          preserveExistingCode: Boolean(preserveExistingCode),
          ...(extraOpts?.isChecklistFix ? { isChecklistFix: true } : {}),
          ...(lockedCueIndices.length ? { selectedCueIndices: lockedCueIndices } : {}),
          async: true,
          ...buildVlmBodyFields(),
        },
      });
      if (res.async && res.jobId) {
        await awaitVideoJob(
          res.jobId,
          preserveExistingCode && ins
            ? '正在局部微调代码、质检并生成 30fps 预览…'
            : '正在生成本段代码、6 帧拼图与 30fps 预览…',
          { label: preserveExistingCode && ins ? '视频单段代码精修' : '视频单段代码生成', projectId, sceneId },
        );
        await ctx.loadProjectDetail(projectId, { preserveError: false, targetSceneId: sceneId });
      } else if (res.scene) {
        const idx = scenes.value.findIndex((s) => s.id === sceneId);
        if (idx >= 0) scenes.value[idx] = res.scene;
      }
      succeeded = true;
      previewingHistoryIndex.value = null;
      pendingSeekSec.value = focusSec;
      const latestScene = scenes.value.find((s) => s.id === sceneId);
      const hasPreviewWarn = Boolean(latestScene?.previewWarning || latestScene?.qcReport?.previewWarning);
      previewTab.value = (hasPreviewWarn && !latestScene?.previewClipUrl && hasContactSheet.value) ? 'sheet' : 'scene';
      inspectorTab.value = 'tweak';
      if (instructionOverride === null) {
        clearSelectedCues();
        rewriteInstruction.value = '';
      }
      wb.notify?.({
        type: (latestScene?.status === 'QC_WARN' || hasPreviewWarn) ? 'warning' : 'success',
        title: hasPreviewWarn
          ? '本段已保存，可重新渲染预览'
          : (latestScene?.status === 'QC_WARN' ? '预览已生成（含质检告警）' : '本段预览已生成'),
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成，原有画面已保留' });
      } else {
        lastFailedAction.value = preserveExistingCode ? 'partial_edit' : 'scene_regen';
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      if (!succeeded) {
        try { await ctx.loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId }); } catch { /* ignore */ }
      }
    }
  }

  async function runFixSelectedQcIssues() {
    if (!activeScene.value || busy.value) return;
    const chosen = activeQcDiagItems.value.filter((it) => selectedQcDiagIds.value.includes(it.id));
    const lines = chosen.map((it, i) => `${i + 1}. ${it.fixInstruction || it.text}`);
    const instruction = lines.length > 0
      ? `请仅针对以下质检清单精准修复，保留其余正常镜头与道具造型：\n${lines.join('\n')}`
      : '请根据上一轮质检反馈修复本段构图、居中与动作问题，保留原有正常镜头。';
    await runRegenerateSceneCode(true, instruction, { isChecklistFix: true });
  }

  async function runGuidedRegenerateFromQc() {
    if (!activeScene.value || busy.value) return;
    const summaries = activeQcDiagItems.value
      .slice(0, 4)
      .map((it) => String(it.text || '').trim())
      .filter(Boolean);
    const hint = summaries.length > 0
      ? `请彻底换一套更清爽稀疏的版面结构从零重画，重点避免上一版反复出现的问题：${summaries.join('；')}。`
      : '请彻底换一套更清爽稀疏的版面结构从零重画，留足安全边距并避免文字重叠或压字幕。';
    await runRegenerateSceneCode(false, hint);
  }

  async function runDirectTweakScene() {
    if (!activeScene.value || busy.value || !hasDirectTweakChanges.value) return;
    const sceneId = activeScene.value.id;
    const textEdits = directTextEntries.value
      .filter((it) => it.editedText !== it.originalText)
      .map((it) => ({
        from: it.originalText,
        to: it.editedText,
        scope: 'text',
        cueIndex: it.cueIndex,
        occurrence: it.occurrence,
      }));
    if (directFindText.value && directFindText.value !== directReplaceText.value && directFindMatchCount.value > 0) {
      textEdits.push({
        from: directFindText.value,
        to: directReplaceText.value,
        scope: 'all',
      });
    }
    const body = { previewFps: 30 };
    if (textEdits.length > 0) body.textEdits = textEdits;
    if (directLayoutDirty.value) {
      body.layoutTweaks = {
        global: { ...directLayoutDraft.global },
        cues: Object.fromEntries(
          Object.entries(directLayoutDraft.cues).map(([k, v]) => [k, { ...v }]),
        ),
      };
    }
    if (directCameraDirty.value) {
      body.cameraTweaks = directCameraDraft.value
        .filter((it) => it.cameraPreset !== it.origPreset || it.cueTransition !== it.origTransition)
        .map((it) => ({
          cueIndex: it.cueIndex,
          cameraPreset: it.cameraPreset,
          cueTransition: it.cueTransition,
        }));
    }
    clearErrorState();
    busyAction.value = 'direct_tweak';
    let signal = null;
    try {
      signal = beginSyncVideoProgress('正在应用文字与布局直改并本地重渲染（不耗模型额度）…', {
        label: '零模型画面直改',
        projectId: activeProject.value?.id || '',
        sceneId,
      });
      const res = await wb.request(`/api/video/scenes/${sceneId}/direct-tweak`, {
        method: 'POST',
        body,
        signal,
      });
      if (res.scene) {
        const idx = scenes.value.findIndex((s) => s.id === sceneId);
        if (idx >= 0) scenes.value[idx] = res.scene;
        syncDirectTweakDraftFromScene(res.scene);
      }
      if (res.previewVideoUrl && activeProject.value) {
        activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
      }
      previewingHistoryIndex.value = null;
      previewTab.value = 'scene';
      wb.notify?.({
        type: res.scene?.status === 'QC_WARN' ? 'warning' : 'success',
        title: res.appliedSummary ? `已本地重渲染（${res.appliedSummary}）` : '已完成文字与布局直改并更新预览',
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止重渲染，原有画面已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress(signal);
      busyAction.value = '';
    }
  }

  async function dismissActiveSceneQc() {
    if (!activeScene.value || busy.value) return;
    const sceneId = activeScene.value.id;
    try {
      const res = await wb.request(`/api/video/scenes/${sceneId}/dismiss-qc`, { method: 'POST' });
      if (res?.scene) {
        const idx = scenes.value.findIndex((s) => s.id === sceneId);
        if (idx >= 0) scenes.value[idx] = res.scene;
      }
      qcDiagExpanded.value = false;
      wb.notify?.({ type: 'success', title: '已忽略告警，本段按通过放行' });
    } catch (err) {
      errorMsg.value = err.message;
    }
  }

  async function runPreviewSceneOnly(previewFps = 30) {
    if (!activeScene.value || busy.value) return;
    const sceneId = activeScene.value.id;
    clearErrorState();
    busyAction.value = 'preview_only';
    let signal = null;
    try {
      signal = beginSyncVideoProgress(`正在重新渲染 ${previewFps}fps 预览…`, {
        label: '视频预览重渲染',
        projectId: activeProject.value?.id || '',
        sceneId,
      });
      const res = await wb.request(`/api/video/scenes/${sceneId}/preview-only`, {
        method: 'POST',
        body: { previewFps },
        signal,
      });
      if (res.scene) {
        const idx = scenes.value.findIndex((s) => s.id === sceneId);
        if (idx >= 0) scenes.value[idx] = res.scene;
      }
      if (res.previewVideoUrl && activeProject.value) {
        activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
      }
      previewingHistoryIndex.value = null;
      previewTab.value = 'scene';
      wb.notify?.({ type: 'success', title: `已更新 ${previewFps}fps 预览` });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止重渲染，原有预览已保留' });
      } else {
        lastFailedAction.value = 'preview_only';
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress(signal);
      busyAction.value = '';
    }
  }

  async function runOptimizeScenePerformance() {
    if (!activeScene.value?.codeContent) return;
    const perfIns = '请优化本段 HTML/SVG 渲染性能防止编码超时：减少高频 DOM 重建与大面积阴影滤镜（shadow/blur），改用 CSS transform 与预建 SVG 节点更新属性，同时完整保留当前视觉构图与微调效果。';
    await runRegenerateSceneCode(true, perfIns);
  }

  function openVlmRefineModal() {
    if (!activeScene.value || !activeProject.value) return;
    vlmRefineFocusInput.value = composedEditInstruction.value.trim();
    vlmRefineModalOpen.value = true;
  }

  async function submitVlmRefineFromModal() {
    if (!selectedVlmKey.value) {
      wb.notify?.({ type: 'warning', title: '请先选择一个多模态视觉模型（VLM），再开始看图精修' });
      return;
    }
    const focusText = vlmRefineFocusInput.value.trim();
    vlmRefineModalOpen.value = false;
    await runVlmRefineScene(focusText);
  }

  async function runVlmRefineScene(focusOverride = null) {
    if (!activeScene.value || !activeProject.value || busy.value) return;
    if (!selectedVlmKey.value) {
      vlmRefineModalOpen.value = true;
      wb.notify?.({ type: 'warning', title: '请先选择一个多模态视觉模型（VLM），再点击「开始 VLM 看图精修」' });
      return;
    }
    const projectId = activeProject.value.id;
    const sceneId = activeScene.value.id;
    const instructionText = typeof focusOverride === 'string'
      ? focusOverride.trim()
      : composedEditInstruction.value.trim();
    const lockedCueIndices = [...new Set(selectedCueIndices.value.filter((i) => Number.isInteger(i) && i >= 0))].sort((a, b) => a - b);
    const focusSec = selectedCueItems.value.length ? selectedCueItems.value[0].startSec : null;
    clearErrorState();
    busyAction.value = 'vlm_refine';
    let succeeded = false;
    try {
      const res = await wb.request(`/api/video/scenes/${sceneId}/vlm-refine`, {
        method: 'POST',
        body: {
          instruction: instructionText,
          ...(lockedCueIndices.length ? { selectedCueIndices: lockedCueIndices } : {}),
          async: true,
          ...buildVlmBodyFields(),
        },
      });
      let finalRes = res;
      if (res.async && res.jobId) {
        finalRes = (await awaitVideoJob(
          res.jobId,
          lockedCueIndices.length
            ? `VLM 正在审阅已选 ${lockedCueIndices.length} 句画面并定点精修…`
            : 'VLM 正在审阅 6 帧无字幕拼图并定点精修造型与构图…',
          { label: '视频VLM看图精修', projectId, sceneId },
        )) || res;
        await ctx.loadProjectDetail(projectId, { preserveError: false, targetSceneId: sceneId });
      } else if (res.scene) {
        const idx = scenes.value.findIndex((s) => s.id === sceneId);
        if (idx >= 0) scenes.value[idx] = res.scene;
      }
      succeeded = true;
      previewingHistoryIndex.value = null;
      if (focusSec !== null) pendingSeekSec.value = focusSec;
      previewTab.value = 'scene';
      wb.notify?.({
        type: 'success',
        title: finalRes.refined === false
          ? 'VLM 看图审片已通过，当前画面未发现严重造型或构图缺陷'
          : 'VLM 看图审片并完成定点精修，新预览已更新',
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止 VLM 看图精修，原有画面已保留' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      if (!succeeded) {
        try { await ctx.loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId }); } catch { /* ignore */ }
      }
    }
  }

  async function runRollbackSceneCode(historyIndex = 0) {
    if (!activeScene.value || busy.value) return;
    const idxArg = typeof historyIndex === 'number' && Number.isFinite(historyIndex) ? historyIndex : 0;
    clearErrorState();
    busyAction.value = 'rollback';
    try {
      const res = await wb.request(`/api/video/scenes/${activeScene.value.id}/rollback`, {
        method: 'POST',
        body: { historyIndex: idxArg },
      });
      const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
      if (idx >= 0) scenes.value[idx] = res.scene;
      if (res.previewVideoUrl && activeProject.value) {
        activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
      }
      previewingHistoryIndex.value = null;
      previewTab.value = 'scene';
      wb.notify?.({ type: 'success', title: '已无损切换为当前生效版（原版本已归档到版本线）' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runDeleteSceneVersion(target = 'history', historyIndex = 0) {
    if (!activeScene.value || busy.value) return;
    if (target === 'current') {
      const ok = wb.confirmAction
        ? await wb.confirmAction({
            title: '删除当前版本',
            content: `确认删除当前生效版 v${activeScene.value.codeVersion || 1} 并自动切换到上一版吗？`,
            positiveText: '确认删除',
            type: 'error',
          })
        : window.confirm('确认删除当前生效版并切到上一版？');
      if (!ok) return;
    }
    clearErrorState();
    busyAction.value = 'delete_version';
    try {
      const res = await wb.request(`/api/video/scenes/${activeScene.value.id}/versions/delete`, {
        method: 'POST',
        body: { target, historyIndex },
      });
      const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
      if (idx >= 0) scenes.value[idx] = res.scene;
      if (res.previewVideoUrl && activeProject.value) {
        activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
      }
      if (target === 'current' || previewingHistoryIndex.value === historyIndex) {
        previewingHistoryIndex.value = null;
      } else if (previewingHistoryIndex.value != null && historyIndex < previewingHistoryIndex.value) {
        previewingHistoryIndex.value = previewingHistoryIndex.value - 1;
      }
      wb.notify?.({
        type: 'success',
        title: target === 'current' ? '已删除当前版并切换到上一版' : '已清理该历史版本',
      });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  return {
    ...cuesAndQc,
    vlmRefineModalOpen,
    vlmRefineFocusInput,
    saveActiveScene,
    runRegenerateSceneCode,
    runFixSelectedQcIssues,
    runGuidedRegenerateFromQc,
    runDirectTweakScene,
    dismissActiveSceneQc,
    runPreviewSceneOnly,
    runOptimizeScenePerformance,
    openVlmRefineModal,
    submitVlmRefineFromModal,
    runVlmRefineScene,
    runRollbackSceneCode,
    runDeleteSceneVersion,
  };
}
