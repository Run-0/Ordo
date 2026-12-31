import { computed, reactive, ref, watch } from 'vue';
import {
  buildActiveQcDiagItems,
  formatCueRange,
  formatCueTag,
  normalizeSegmentVisualMode,
} from './videoStudioConstants.js';
import {
  cloneLayoutValues,
  computeQcFixTrend,
  countCodeMatches,
  extractSceneTextEntries,
  isDefaultLayoutValues,
  parseExistingLayoutSpec,
  serializeLayoutSpec,
} from './videoDirectTweakUtils.js';

export function useVideoSceneCuesAndQc(ctx) {
  const {
    activeProjectId,
    activeProject,
    activeScene,
    previewTab,
    sheetViewMode,
    inspectorTab,
  } = ctx;

  const versionHistoryOpen = ref(false);
  const previewingHistoryIndex = ref(null);
  const selectedCueIndices = ref([]);
  const cueInstructions = reactive({});
  const videoCurrentTime = ref(-1);
  const sceneVideoRef = ref(null);
  const pendingSeekSec = ref(null);

  const sceneEdit = reactive({
    badge: '',
    keyword: '',
    narration: '',
    visualIntent: '',
    drawMode: 'simulation_stage',
    subtitles: [],
  });
  const rewriteInstruction = ref('');

  const qcDiagExpanded = ref(false);
  const selectedQcDiagIds = ref([]);

  const directTextEntries = ref([]);
  const directFindText = ref('');
  const directReplaceText = ref('');
  const directLayoutScope = ref('global');
  const directInitialLayoutJson = ref(serializeLayoutSpec(null));
  const directLayoutDraft = reactive({
    global: { scale: 1, offsetX: 0, offsetY: 0 },
    cues: {},
  });
  const directCameraDraft = ref([]);

  const activePreviewSnapshot = computed(() => {
    const idx = previewingHistoryIndex.value;
    if (idx == null || !Array.isArray(activeScene.value?.codeHistory)) return null;
    return activeScene.value.codeHistory[idx] || null;
  });
  const displayedPreviewClipUrl = computed(() => (
    activePreviewSnapshot.value
      ? String(activePreviewSnapshot.value.previewClipUrl || '')
      : String(activeScene.value?.previewClipUrl || '')
  ));
  const displayedContactSheetUrl = computed(() => (
    activePreviewSnapshot.value
      ? String(activePreviewSnapshot.value.contactSheetUrl || '')
      : String(activeScene.value?.contactSheetUrl || '')
  ));
  const displayedBlindContactSheetUrl = computed(() => (
    activePreviewSnapshot.value
      ? String(activePreviewSnapshot.value.blindContactSheetUrl || '')
      : String(activeScene.value?.blindContactSheetUrl || '')
  ));
  const displayedPreviewFrames = computed(() => (
    activePreviewSnapshot.value
      ? (Array.isArray(activePreviewSnapshot.value.previewFrames) ? activePreviewSnapshot.value.previewFrames : [])
      : (Array.isArray(activeScene.value?.previewFrames) ? activeScene.value.previewFrames : [])
  ));
  const hasContactSheet = computed(() =>
    Boolean(
      displayedContactSheetUrl.value
      || displayedBlindContactSheetUrl.value
      || displayedPreviewFrames.value.length,
    ),
  );

  const activeScenePreviewWarning = computed(() =>
    String(activeScene.value?.previewWarning || activeScene.value?.qcReport?.previewWarning || '').trim(),
  );
  const activeSceneVlmDegraded = computed(() => Boolean(activeScene.value?.qcReport?.level2Vlm?.degraded));
  const activeSceneVlmDegradedReason = computed(() =>
    String(activeScene.value?.qcReport?.level2Vlm?.feedback || 'VLM 视觉审片本次调用异常已降级放行，未完成视觉校验。').trim(),
  );

  const activeQcDiagItems = computed(() => buildActiveQcDiagItems(activeScene.value));
  const qcFixTrend = computed(() => computeQcFixTrend(activeScene.value, activeQcDiagItems.value.length));
  const showCompactQcDiagBar = computed(() => {
    if (!activeScene.value || activeScenePreviewWarning.value) return false;
    if (activeScene.value.qcReport?.qcDismissed) return false;
    return activeScene.value.status === 'QC_WARN' || activeQcDiagItems.value.length > 0;
  });
  const qcDiagHeadline = computed(() => {
    const qc = activeScene.value?.qcReport || {};
    const attempts = Number(qc.attempts || qc.qcAttempts || 0);
    const count = activeQcDiagItems.value.length;
    const trend = qcFixTrend.value;
    if (trend.stalled) {
      if (trend.worsened) return `局部修复后告警反增（${trend.trendText}），建议换整段重新生成`;
      if (trend.consecutiveFixCount >= 2) return `已连修 ${trend.consecutiveFixCount} 次仍未清零（${trend.trendText}），建议换整段重新生成`;
      return `局部修复后告警未减少（${trend.trendText}），建议换整段重新生成`;
    }
    if (attempts >= 2 && count > 0) return `后台已自动修复 ${attempts} 轮，仍有 ${count} 项建议优化`;
    if (count > 0) return `质检发现 ${count} 项待优化，可直接按清单一键修复`;
    return '本段存在质检提示，可一键自动修复或忽略放行';
  });

  const directFindMatchCount = computed(() =>
    countCodeMatches(activeScene.value?.codeContent || '', directFindText.value),
  );

  const directLayoutScopeOptions = computed(() => {
    const opts = [{ label: '整段统一微调', value: 'global' }];
    const code = String(activeScene.value?.codeContent || '');
    const subs = sceneEdit.subtitles || [];
    if (code.includes('data-ordo-cue') && subs.length > 0) {
      subs.forEach((sub, idx) => {
        const hasCueTweak = !isDefaultLayoutValues(directLayoutDraft.cues[String(idx)]);
        opts.push({
          label: `仅第 ${idx + 1} 句（${formatCueRange(sub)}）${hasCueTweak ? ' · 已调' : ''}`,
          value: `cue:${idx}`,
        });
      });
    }
    return opts;
  });

  const directActiveLayout = computed(() => {
    if (directLayoutScope.value.startsWith('cue:')) {
      const idx = directLayoutScope.value.slice(4);
      return directLayoutDraft.cues[idx] || { scale: 1, offsetX: 0, offsetY: 0 };
    }
    return directLayoutDraft.global;
  });

  const hasAnyLayoutTweak = computed(() => !isDefaultLayoutValues(directActiveLayout.value));

  const directLayoutDirty = computed(() =>
    serializeLayoutSpec(directLayoutDraft) !== directInitialLayoutJson.value,
  );

  const directEditedTextCount = computed(() =>
    directTextEntries.value.filter((it) => it.editedText !== it.originalText).length,
  );

  const hasDirectFindReplaceReady = computed(() => {
    const f = directFindText.value;
    return f.length > 0 && f !== directReplaceText.value && directFindMatchCount.value > 0;
  });

  const directCameraDirtyCount = computed(() =>
    directCameraDraft.value.filter(
      (it) => it.cameraPreset !== it.origPreset || it.cueTransition !== it.origTransition,
    ).length,
  );
  const directCameraDirty = computed(() => directCameraDirtyCount.value > 0);
  const hasAnyCustomCamera = computed(() =>
    directCameraDraft.value.some((it) => it.cameraPreset !== 'auto' || it.cueTransition !== 'blur_dissolve'),
  );

  const directTweakChangeCount = computed(() => (
    directEditedTextCount.value
    + (hasDirectFindReplaceReady.value ? 1 : 0)
    + (directLayoutDirty.value ? 1 : 0)
    + directCameraDirtyCount.value
  ));

  const hasDirectTweakChanges = computed(() => directTweakChangeCount.value > 0);

  const directTextGroups = computed(() => {
    const subs = sceneEdit.subtitles || [];
    const byCue = new Map();
    for (const item of directTextEntries.value) {
      const key = item.cueIndex >= 0 ? `cue_${item.cueIndex}` : 'global';
      if (!byCue.has(key)) {
        const sub = item.cueIndex >= 0 && item.cueIndex < subs.length ? subs[item.cueIndex] : null;
        byCue.set(key, {
          key,
          cueIndex: item.cueIndex,
          sub,
          label: item.cueIndex >= 0 ? `第 ${item.cueIndex + 1} 句画面文字` : '全局 / 公共画面文字',
          items: [],
        });
      }
      byCue.get(key).items.push(item);
    }
    return Array.from(byCue.values()).sort((a, b) => a.cueIndex - b.cueIndex);
  });

  function syncDirectTweakDraftFromScene(sc) {
    const code = String(sc?.codeContent || '');
    directTextEntries.value = extractSceneTextEntries(code);
    directFindText.value = '';
    directReplaceText.value = '';
    directLayoutScope.value = 'global';
    const parsed = parseExistingLayoutSpec(code);
    directLayoutDraft.global = cloneLayoutValues(parsed.global);
    Object.keys(directLayoutDraft.cues).forEach((k) => { delete directLayoutDraft.cues[k]; });
    Object.entries(parsed.cues).forEach(([k, v]) => {
      directLayoutDraft.cues[k] = cloneLayoutValues(v);
    });
    directInitialLayoutJson.value = serializeLayoutSpec(directLayoutDraft);
    const subs = Array.isArray(sc?.subtitles) ? sc.subtitles : [];
    directCameraDraft.value = subs.map((sub, idx) => {
      const preset = String(sub?.cameraPreset || 'auto').trim().toLowerCase() || 'auto';
      const trans = String(sub?.cueTransition || 'blur_dissolve').trim().toLowerCase() || 'blur_dissolve';
      return {
        cueIndex: idx,
        sub,
        text: String(sub?.text || '').trim(),
        cameraPreset: preset,
        cueTransition: trans,
        origPreset: preset,
        origTransition: trans,
      };
    });
  }

  function updateDirectCameraField(cueIndex, field, value) {
    const item = directCameraDraft.value[cueIndex];
    if (!item) return;
    item[field] = value;
  }

  function resetDirectCameraDraft() {
    directCameraDraft.value.forEach((item) => {
      item.cameraPreset = 'auto';
      item.cueTransition = 'blur_dissolve';
    });
  }

  function updateDirectLayoutField(field, value) {
    if (directLayoutScope.value.startsWith('cue:')) {
      const idx = directLayoutScope.value.slice(4);
      const cur = cloneLayoutValues(directLayoutDraft.cues[idx]);
      cur[field] = value;
      if (isDefaultLayoutValues(cur)) {
        delete directLayoutDraft.cues[idx];
      } else {
        directLayoutDraft.cues[idx] = cur;
      }
    } else {
      const cur = cloneLayoutValues(directLayoutDraft.global);
      cur[field] = value;
      directLayoutDraft.global = cur;
    }
  }

  function resetDirectLayoutCurrentScope() {
    if (directLayoutScope.value.startsWith('cue:')) {
      const idx = directLayoutScope.value.slice(4);
      delete directLayoutDraft.cues[idx];
    } else {
      directLayoutDraft.global = { scale: 1, offsetX: 0, offsetY: 0 };
    }
  }

  function resetDirectTweakDraft() {
    syncDirectTweakDraftFromScene(activeScene.value);
  }

  watch(activeQcDiagItems, (items) => {
    selectedQcDiagIds.value = items.map((it) => it.id);
    qcDiagExpanded.value = false;
  }, { immediate: true });

  const selectedCueItems = computed(() => {
    const subs = sceneEdit.subtitles || [];
    return selectedCueIndices.value
      .filter((idx) => idx >= 0 && idx < subs.length)
      .map((idx) => {
        const sub = subs[idx];
        return {
          idx,
          sub,
          startSec: Number(sub?.startSec || 0),
          endSec: Number(sub?.endSec || 0),
          displayRange: formatCueRange(sub),
          tagRange: formatCueTag(sub),
          note: String(cueInstructions[idx] || '').trim(),
        };
      })
      .sort((a, b) => (a.startSec - b.startSec) || (a.idx - b.idx));
  });

  const activePlayingCueIndex = computed(() => {
    const t = videoCurrentTime.value;
    if (t < 0 || !sceneEdit.subtitles.length) return -1;
    return sceneEdit.subtitles.findIndex((sub, idx) => {
      const start = Number(sub?.startSec || 0);
      const end = Number(sub?.endSec || 0);
      const isLast = idx === sceneEdit.subtitles.length - 1;
      return t >= start && (isLast ? t <= end + 0.2 : t < end);
    });
  });

  const activePlayingCue = computed(() =>
    activePlayingCueIndex.value >= 0 ? sceneEdit.subtitles[activePlayingCueIndex.value] : null,
  );

  const commonInstructionPlaceholder = computed(() =>
    selectedCueItems.value.length > 0 ? '输入选中片段的统一修改要求（可选）' : '输入本段画面修改要求',
  );

  const composedEditInstruction = computed(() => {
    const common = rewriteInstruction.value.trim();
    const items = selectedCueItems.value;
    if (!items.length) return common;
    const hasPerCueNotes = items.some((it) => it.note.length > 0);
    if (!hasPerCueNotes) {
      if (!common) return '';
      const ranges = items.map((it) => it.tagRange).join('、');
      return `请针对以下时间区间统一进行局部微调，未提及区间保持不变：\n${ranges}\n修改要求：${common}`;
    }
    const lines = ['请按以下时间区间进行局部微调，未提及区间保持不变：'];
    for (const it of items) {
      lines.push(`- ${it.tagRange} ${it.note || '（按下方公共要求调整）'}`);
    }
    if (common) lines.push(`公共修改要求：${common}`);
    return lines.join('\n');
  });

  const canSubmitPartialEdit = computed(() => Boolean(composedEditInstruction.value.trim()));

  function isCueSelected(idx) {
    return selectedCueIndices.value.includes(idx);
  }

  function toggleCueSelect(idx) {
    const pos = selectedCueIndices.value.indexOf(idx);
    if (pos >= 0) {
      selectedCueIndices.value = selectedCueIndices.value.filter((i) => i !== idx);
    } else {
      selectedCueIndices.value = [...selectedCueIndices.value, idx];
    }
  }

  function removeSelectedCue(idx) {
    selectedCueIndices.value = selectedCueIndices.value.filter((i) => i !== idx);
  }

  function clearSelectedCues() {
    selectedCueIndices.value = [];
    Object.keys(cueInstructions).forEach((k) => { delete cueInstructions[k]; });
  }

  function toggleSelectAllCues() {
    if (selectedCueIndices.value.length === sceneEdit.subtitles.length) {
      clearSelectedCues();
    } else {
      selectedCueIndices.value = sceneEdit.subtitles.map((_, idx) => idx);
    }
  }

  function resetSceneEditorState() {
    clearSelectedCues();
    rewriteInstruction.value = '';
    videoCurrentTime.value = -1;
    pendingSeekSec.value = null;
    versionHistoryOpen.value = false;
    previewingHistoryIndex.value = null;
  }

  function selectVersionForPreview(idx) {
    previewingHistoryIndex.value = idx;
    if (idx != null) {
      const snap = activeScene.value?.codeHistory?.[idx];
      if (snap && !snap.previewClipUrl && (snap.contactSheetUrl || snap.blindContactSheetUrl || snap.previewFrames?.length)) {
        previewTab.value = 'sheet';
      } else {
        previewTab.value = 'scene';
      }
    } else {
      previewTab.value = 'scene';
    }
  }

  function toggleQcDiagItem(id) {
    if (selectedQcDiagIds.value.includes(id)) {
      selectedQcDiagIds.value = selectedQcDiagIds.value.filter((x) => x !== id);
    } else {
      selectedQcDiagIds.value = [...selectedQcDiagIds.value, id];
    }
  }

  watch(activeScene, (sc, prevSc) => {
    if (!sc) return;
    const switchedScene = !prevSc || prevSc.id !== sc.id;
    if (!sc.blindContactSheetUrl && sheetViewMode.value === 'blind') {
      sheetViewMode.value = 'subtitled';
    }
    if (previewTab.value === 'sheet' && !sc.contactSheetUrl && !sc.blindContactSheetUrl && !(sc.previewFrames?.length)) {
      previewTab.value = 'scene';
    }
    sceneEdit.badge = sc.badge || '';
    sceneEdit.keyword = sc.keyword || '';
    sceneEdit.narration = sc.narration || '';
    sceneEdit.visualIntent = sc.visualIntent || '';
    const projFallbackMode = normalizeSegmentVisualMode(activeProject.value?.factBundle?.visualMode, 'simulation_stage');
    sceneEdit.drawMode = normalizeSegmentVisualMode(sc.drawMode, projFallbackMode);
    sceneEdit.subtitles = Array.isArray(sc.subtitles) ? sc.subtitles.map((s) => ({ ...s })) : [];
    if (switchedScene) {
      resetSceneEditorState();
      syncDirectTweakDraftFromScene(sc);
      inspectorTab.value = sc.codeContent ? 'tweak' : 'script';
    } else {
      if (String(prevSc?.codeContent || '') !== String(sc.codeContent || '')) {
        syncDirectTweakDraftFromScene(sc);
      }
      if (!sc.codeContent && inspectorTab.value === 'direct') {
        inspectorTab.value = 'script';
      }
      if (previewingHistoryIndex.value != null && (!Array.isArray(sc.codeHistory) || previewingHistoryIndex.value >= sc.codeHistory.length)) {
        previewingHistoryIndex.value = null;
      }
    }
  });

  watch(activeProjectId, () => {
    previewingHistoryIndex.value = null;
  });

  function seekToCue(sub) {
    const target = Math.max(0, Number(sub?.startSec || 0) + 0.08);
    previewTab.value = 'scene';
    videoCurrentTime.value = target;
    if (sceneVideoRef.value && Number.isFinite(sceneVideoRef.value.duration) && sceneVideoRef.value.duration > 0.1) {
      const maxSeek = Math.max(0, sceneVideoRef.value.duration - 0.1);
      sceneVideoRef.value.currentTime = Math.min(target, maxSeek);
    } else {
      pendingSeekSec.value = target;
    }
  }

  function onSceneVideoTimeUpdate(event) {
    const el = event?.target || sceneVideoRef.value;
    if (!el) return;
    const t = Number(el.currentTime);
    if (Number.isFinite(t)) videoCurrentTime.value = t;
  }

  function onSceneVideoLoaded() {
    if (pendingSeekSec.value == null || !sceneVideoRef.value) return;
    const rawDur = Number(sceneVideoRef.value.duration);
    const maxSeek = Number.isFinite(rawDur) && rawDur > 0.1 ? rawDur - 0.1 : pendingSeekSec.value;
    const target = Math.min(Math.max(0, pendingSeekSec.value), maxSeek);
    sceneVideoRef.value.currentTime = target;
    videoCurrentTime.value = target;
    pendingSeekSec.value = null;
  }

  function setSceneVideoEl(el) { sceneVideoRef.value = el; }

  return {
    versionHistoryOpen,
    previewingHistoryIndex,
    selectedCueIndices,
    cueInstructions,
    videoCurrentTime,
    pendingSeekSec,
    sceneEdit,
    rewriteInstruction,
    qcDiagExpanded,
    selectedQcDiagIds,
    activePreviewSnapshot,
    displayedPreviewClipUrl,
    displayedContactSheetUrl,
    displayedBlindContactSheetUrl,
    displayedPreviewFrames,
    hasContactSheet,
    activeScenePreviewWarning,
    activeSceneVlmDegraded,
    activeSceneVlmDegradedReason,
    activeQcDiagItems,
    qcFixTrend,
    showCompactQcDiagBar,
    qcDiagHeadline,
    directTextEntries,
    directTextGroups,
    directFindText,
    directReplaceText,
    directFindMatchCount,
    directLayoutScope,
    directLayoutScopeOptions,
    directLayoutDraft,
    directActiveLayout,
    hasAnyLayoutTweak,
    directLayoutDirty,
    directCameraDraft,
    directCameraDirty,
    hasAnyCustomCamera,
    directTweakChangeCount,
    hasDirectTweakChanges,
    syncDirectTweakDraftFromScene,
    updateDirectLayoutField,
    updateDirectCameraField,
    resetDirectCameraDraft,
    resetDirectLayoutCurrentScope,
    resetDirectTweakDraft,
    selectedCueItems,
    activePlayingCueIndex,
    activePlayingCue,
    commonInstructionPlaceholder,
    composedEditInstruction,
    canSubmitPartialEdit,
    isCueSelected,
    toggleCueSelect,
    removeSelectedCue,
    clearSelectedCues,
    toggleSelectAllCues,
    resetSceneEditorState,
    selectVersionForPreview,
    toggleQcDiagItem,
    seekToCue,
    onSceneVideoTimeUpdate,
    onSceneVideoLoaded,
    setSceneVideoEl,
  };
}
