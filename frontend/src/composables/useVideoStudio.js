import { computed, onMounted, reactive, ref, watch } from 'vue';

export function useVideoStudio(wb) {

  const busyAction = ref('');
  const busy = computed(() => Boolean(busyAction.value));
  const errorMsg = ref('');
  const lastFailedAction = ref(''); // 'partial_edit' | 'scene_regen' | 'gen_all' | 'gen_sample' | 'render' | 'preview_only' | ''
  const versionHistoryOpen = ref(false);
  const previewingHistoryIndex = ref(null); // null = live active version, number = read-only preview of codeHistory[idx]
  const jobProgress = reactive({
    active: false,
    percent: 0,
    message: '',
    jobId: '',
    indeterminate: false,
    cancelling: false,
  });
  let videoAbortController = null;

  const styles = ref([]);
  const bgmTracks = ref([]);
  const knowledgeSourceCount = ref(0);
  const projects = ref([]);
  const activeProjectId = ref(null);
  const activeProject = ref(null);
  const scenes = ref([]);
  const activeSceneId = ref('');
  const studioStep = ref('concepts'); // 'concepts' | 'storyboard' | 'sample' | 'export'
  const previewTab = ref('scene'); // 'scene' | 'sheet' | 'full'
  const sheetViewMode = ref('subtitled'); // 'subtitled' | 'blind'
  const inspectorTab = ref('tweak'); // 'tweak' | 'script'
  const settingsDrawerOpen = ref(false);
  const visualBibleExpanded = ref(false);
  const selectedCueIndices = ref([]);
  const cueInstructions = reactive({});
  const videoCurrentTime = ref(-1);
  const exportFps = ref(60);
  const importItemId = ref(null);
  const selectedVlmKey = ref(''); // '' = disabled, or 'providerId::model'

  const bgmFileInputRef = ref(null);
  const styleFileInputRef = ref(null);

  const useKnowledgeBase = ref(false);
  const createForm = reactive({
    contentTrack: 'auto',
    visualMode: 'auto',
    targetDurationSec: 0,
    directionNote: '',
    topic: '',
    referenceText: '',
    styleId: '',
    audioMode: 'cinema_sfx',
    bgmId: '',
    bgmBpm: 120,
    bgmBeatOffsetMs: 0,
  });

  // Step 1 editable concept metaphors state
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
    if (totalSec < 60) {
      return `共 ${cnt} 段 · 预计约 ${totalSec} 秒`;
    }
    const mins = Math.floor(totalSec / 60);
    const rem = totalSec % 60;
    return rem === 0
      ? `共 ${cnt} 段 · 预计约 ${mins} 分钟`
      : `共 ${cnt} 段 · 预计约 ${mins} 分 ${rem} 秒`;
  });

  const sceneEdit = reactive({
    badge: '',
    keyword: '',
    narration: '',
    visualIntent: '',
    drawMode: 'simulation_stage',
    subtitles: [],
  });
  const rewriteInstruction = ref('');

  const styleModalOpen = ref(false);
  const vlmRefineModalOpen = ref(false);
  const vlmRefineFocusInput = ref('');
  const qcDiagExpanded = ref(false);
  const selectedQcDiagIds = ref([]);
  const styleImportForm = reactive({ name: '', rawInput: '' });
  const importedStyle = ref(null);
  const importedAdaptNotes = ref([]);
  const stylePreviewResult = reactive({ previewFrameUrl: '', previewClipUrl: '' });

  const audioModeOptions = [
    { label: '仅画面音效', value: 'cinema_sfx' },
    { label: '节奏配乐', value: 'beat_sync' },
    { label: '纯静音', value: 'silent' },
  ];
  const segmentVisualModeOptions = [
    {
      type: 'group',
      label: '动态演示',
      key: 'grp-dynamic',
      children: [
        { label: '动态物理仿真', value: 'simulation_stage' },
        { label: '系统拓扑与数据流', value: 'architecture_flow' },
        { label: '几何与坐标推演', value: 'geometry_proof' },
      ],
    },
    {
      type: 'group',
      label: '信息与对照',
      key: 'grp-info',
      children: [
        { label: '数据图表信息图', value: 'editorial_infographic' },
        { label: '左右对照 / AB 实验', value: 'split_comparison' },
        { label: '时间长河与路线演进', value: 'timeline_journey' },
      ],
    },
    {
      type: 'group',
      label: '板书与排版',
      key: 'grp-typo',
      children: [
        { label: '手绘白板草图', value: 'whiteboard_sketch' },
        { label: '全屏大字快剪', value: 'kinetic_typo' },
      ],
    },
    {
      type: 'group',
      label: '软件与实操',
      key: 'grp-software',
      children: [
        { label: '代码与终端演示', value: 'code_terminal' },
        { label: '产品界面微演示', value: 'ui_mockup' },
      ],
    },
  ];
  const concreteVisualModeSet = new Set(
    segmentVisualModeOptions.flatMap((grp) => (Array.isArray(grp.children) ? grp.children.map((c) => c.value) : [])),
  );
  function normalizeSegmentVisualMode(val, fallback = 'simulation_stage') {
    const clean = String(val || '').trim().toLowerCase();
    return concreteVisualModeSet.has(clean) ? clean : fallback;
  }
  const visualModeOptions = [
    { label: 'AI 自动混搭', value: 'auto' },
    { label: '动态仿真', value: 'simulation_stage' },
    { label: '手绘白板', value: 'whiteboard_sketch' },
    { label: '大字快剪', value: 'kinetic_typo' },
    { label: '无框信息图', value: 'editorial_infographic' },
  ];
  const targetDurationOptions = [
    { label: '自动', value: 0 },
    { label: '约 30 秒', value: 30 },
    { label: '约 1 分钟', value: 60 },
    { label: '约 2 分钟', value: 120 },
    { label: '约 3 分钟', value: 180 },
  ];

  function getStyleSwatchBg(st) {
    const stops = Array.isArray(st?.meta?.bgStops) && st.meta.bgStops.length >= 2
      ? st.meta.bgStops
      : ['#0B1221', '#162238'];
    return {
      background: `linear-gradient(135deg, ${stops[0]} 0%, ${stops[1]} 100%)`,
    };
  }

  function getStyleSwatchCard(st) {
    return {
      background: st?.meta?.surface || 'rgba(30, 41, 59, 0.85)',
      borderColor: st?.meta?.surfaceBorder || 'rgba(148, 163, 184, 0.25)',
      borderRadius: st?.meta?.cardRadius === '8px' ? '3px' : '5px',
    };
  }

  function getStyleSwatchInk(st) {
    return { background: st?.meta?.textPrimary || '#F8FAFC' };
  }

  function getStyleSwatchAccent(st) {
    return { background: st?.meta?.accent || '#F59E0B' };
  }

  const isLandscapeCinema = computed(() => true);
  const activeScene = computed(() => scenes.value.find((s) => s.id === activeSceneId.value) || scenes.value[0] || null);
  const firstSceneHasPreview = computed(() => Boolean(scenes.value[0]?.previewClipUrl));
  const activeVisualBible = computed(() => String(activeProject.value?.factBundle?.visualBible || '').trim());
  const customStyles = computed(() => styles.value.filter((s) => s.userId != null));
  const activeStyleName = computed(() => {
    const sid = activeProject.value?.styleId;
    if (!sid) return '';
    const found = styles.value.find((s) => s.id === sid);
    return found?.name || '';
  });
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
      || displayedPreviewFrames.value.length
    )
  );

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
          children: models.map((m) => ({
            label: `VLM · ${p.name} / ${m}`,
            value: `${p.id}::${m}`,
          })),
        };
      })
      .filter((g) => g.children.length > 0);
    return [...base, ...groups];
  });

  function buildVlmBodyFields() {
    const raw = String(selectedVlmKey.value || '').trim();
    const sep = raw.indexOf('::');
    if (sep <= 0) return {};
    return {
      vlmProviderId: raw.slice(0, sep),
      vlmModel: raw.slice(sep + 2),
    };
  }

  const activeScenePreviewWarning = computed(() =>
    String(activeScene.value?.previewWarning || activeScene.value?.qcReport?.previewWarning || '').trim()
  );

  const activeSceneVlmDegraded = computed(() =>
    Boolean(activeScene.value?.qcReport?.level2Vlm?.degraded)
  );

  const activeSceneVlmDegradedReason = computed(() =>
    String(activeScene.value?.qcReport?.level2Vlm?.feedback || 'VLM 视觉审片本次调用异常已降级放行，未完成视觉校验。').trim()
  );

  const errorRecoveryActions = computed(() => {
    const msg = String(errorMsg.value || '');
    if (!msg) return [];
    const actions = [];
    const hasCode = Boolean(activeScene.value?.codeContent);
    const isRenderTimeout = /渲染超时|熔断|SLOW_FRAME_PERF|单帧绘制耗时|渲染服务暂时不可用/i.test(msg);
    const isCodeOrPatchFail = /补丁|运行期错误|JS 执行失败|上下文超出|64KB/i.test(msg);
    const isBudgetCap = /每日防刷上限|DAILY_LIMIT_REACHED/i.test(msg);

    if (isBudgetCap) {
      actions.push({ key: 'open_ai_settings', label: '去系统设置调整预算', primary: true });
    }
    if (isRenderTimeout && hasCode) {
      actions.push({ key: 'optimize_perf', label: '精简绘制开销', primary: true });
      actions.push({ key: 'preview_15fps', label: '快速预览 (15fps)', primary: false });
    }
    if (isCodeOrPatchFail && activeScene.value) {
      actions.push({ key: 'full_rewrite', label: '改用整段重写', primary: true });
    }
    if (lastFailedAction.value === 'gen_all' && activeProject.value) {
      actions.push({ key: 'resume_all', label: '从失败段断点续跑', primary: true });
    } else if (lastFailedAction.value === 'partial_edit' && canSubmitPartialEdit.value && !isRenderTimeout && !isBudgetCap) {
      actions.push({ key: 'retry_partial', label: '重试本次微调', primary: !isCodeOrPatchFail });
    } else if (lastFailedAction.value === 'scene_regen' && activeScene.value && !isCodeOrPatchFail && !isBudgetCap) {
      actions.push({ key: 'full_rewrite', label: '重试生成本段', primary: true });
    }
    if (activeScene.value?.codeHistory?.length) {
      actions.push({ key: 'rollback_prev', label: '回退上一版', primary: false });
    }
    return actions.slice(0, 4);
  });

  function clearErrorState() {
    errorMsg.value = '';
    lastFailedAction.value = '';
  }

  function formatShortTime(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return `${hh}:${mm}`;
  }

  function isCancelledError(err) {
    return Boolean(err?.cancelled || err?.code === 'USER_CANCELLED');
  }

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

  function formatPlainQcText(issueOrMsg) {
    if (issueOrMsg && typeof issueOrMsg === 'object' && String(issueOrMsg.userMessage || '').trim()) {
      return String(issueOrMsg.userMessage).trim();
    }
    const raw = typeof issueOrMsg === 'string' ? issueOrMsg : String(issueOrMsg?.message || '');
    if (!raw.trim()) return '';
    let text = raw.trim();
    let timePrefix = '';
    const tm = text.match(/^t=(\d+(?:\.\d+)?)s\s*/i);
    if (tm) {
      timePrefix = `第 ${Number(tm[1]).toFixed(1)} 秒：`;
      text = text.slice(tm[0].length);
    }
    text = text
      .replace(/\s*\((?:bottom|box|top|left|right)=[^)]*\)/gi, '')
      .replace(/；检测到[\s\S]*$/g, '')
      .replace(/文字「([^」]+)」侵入底部字幕带/, '文字「$1」位置偏低，可能会被底部字幕挡住')
      .replace(/文字「([^」]+)」超出画面安全区/, '文字「$1」贴近或超出画面边缘，建议往里收一点')
      .replace(/文字「([^」]+)」与「([^」]+)」发生重叠/, '「$1」与「$2」两段文字有重叠')
      .replace(/\s*\b(SUBTITLE_BAND_POLLUTION|SAFE_AREA_OVERFLOW|TEXT_OVERLAP|CSS_SYNTAX_ERROR|SUBTITLE_MISSING|FREEZE_FRAME)\b\s*/g, ' ')
      .trim();
    return `${timePrefix}${text}`;
  }

  const activeQcDiagItems = computed(() => {
    const qc = activeScene.value?.qcReport;
    if (!qc || typeof qc !== 'object') return [];
    const items = [];
    const seen = new Set();
    const pushUnique = (id, badge, kind, text, fixInstruction = '') => {
      const clean = String(text || '').trim();
      if (!clean || seen.has(clean)) return;
      seen.add(clean);
      items.push({ id, badge, kind, text: clean, fixInstruction: String(fixInstruction || '').trim() });
    };
    const l1 = qc.level1 || qc;
    if (Array.isArray(l1?.issues)) {
      const groupedSubBand = new Map();
      const pendingOrder = [];
      l1.issues.forEach((it, idx) => {
        const rawMsg = String(it?.message || '').trim();
        const fixMsg = String(it?.fixHint || rawMsg).trim();
        if (!rawMsg && !it?.userMessage) return;
        // Merge legacy fragmented same-row SUBTITLE_BAND_POLLUTION items into one plain-Chinese entry
        const isSubBand = it?.code === 'SUBTITLE_BAND_POLLUTION' || rawMsg.includes('侵入底部字幕带');
        const box0 = Array.isArray(it?.boxes) && it.boxes[0] ? it.boxes[0] : null;
        const tMatch = rawMsg.match(/^t=(\d+(?:\.\d+)?)s/i);
        const fragMatch = rawMsg.match(/文字「([^」]+)」/);
        if (isSubBand && !it?.userMessage && box0 && tMatch && fragMatch) {
          const yBucket = Math.round(Number(box0.y || 0) / 14);
          const gKey = `${tMatch[1]}::${yBucket}`;
          if (!groupedSubBand.has(gKey)) {
            const entry = {
              kind: 'sub_group',
              id: `l1-sub-${idx}`,
              timeSec: Number(tMatch[1]),
              fragments: [],
              fixes: [],
            };
            groupedSubBand.set(gKey, entry);
            pendingOrder.push(entry);
          }
          const entry = groupedSubBand.get(gKey);
          entry.fragments.push({ x: Number(box0.x || 0), text: fragMatch[1] });
          if (fixMsg) entry.fixes.push(fixMsg);
        } else {
          pendingOrder.push({
            kind: 'single',
            id: `l1-${idx}`,
            text: formatPlainQcText(it),
            fix: fixMsg,
          });
        }
      });
      pendingOrder.forEach((entry) => {
        if (entry.kind === 'sub_group') {
          entry.fragments.sort((a, b) => a.x - b.x);
          const merged = entry.fragments.map((f) => f.text).join('').slice(0, 48);
          pushUnique(
            entry.id,
            '画面质检',
            'l1',
            `第 ${entry.timeSec.toFixed(1)} 秒：文字「${merged}」位置偏低，可能会被底部字幕挡住`,
            entry.fixes.join('\n'),
          );
        } else {
          pushUnique(entry.id, '画面质检', 'l1', entry.text, entry.fix);
        }
      });
    }
    if (Array.isArray(l1?.warnings)) {
      l1.warnings.forEach((w, idx) => {
        const rawMsg = String(w?.message || '').trim();
        const fixMsg = String(w?.fixHint || rawMsg).trim();
        if (!rawMsg && !w?.userMessage) return;
        pushUnique(`l1-warn-${idx}`, '构图建议', 'l1', formatPlainQcText(w), fixMsg);
      });
    }
    const vlm = qc.level2Vlm;
    if (vlm && typeof vlm === 'object' && !vlm.skipped && vlm.passed === false) {
      const defects = Array.isArray(vlm.defects) ? vlm.defects.filter((d) => d && (d.issue || d.fixInstruction)) : [];
      if (defects.length > 0) {
        defects.slice(0, 5).forEach((d, idx) => {
          const frameTag = d.frame ? `帧${String(d.frame).replace(/^帧/, '')}` : `建议${idx + 1}`;
          const summary = formatPlainQcText(String(d.issue || d.fixInstruction || '').trim());
          const fix = String(d.fixInstruction || d.issue || '').trim();
          pushUnique(`vlm-${idx}`, frameTag, 'vlm', summary, `[${frameTag}] ${summary}${fix && fix !== summary ? ` -> ${fix}` : ''}`);
        });
      } else if (vlm.feedback) {
        pushUnique('vlm-fb', '视觉审片', 'vlm', formatPlainQcText(vlm.feedback), vlm.feedback);
      }
    }
    return items;
  });

  const showCompactQcDiagBar = computed(() => {
    if (!activeScene.value || activeScenePreviewWarning.value) return false;
    if (activeScene.value.qcReport?.qcDismissed) return false;
    return activeScene.value.status === 'QC_WARN' || activeQcDiagItems.value.length > 0;
  });

  const qcDiagHeadline = computed(() => {
    const qc = activeScene.value?.qcReport || {};
    const attempts = Number(qc.attempts || qc.qcAttempts || 0);
    const count = activeQcDiagItems.value.length;
    if (attempts >= 2 && count > 0) {
      return `后台已自动修复 ${attempts} 轮，仍有 ${count} 项建议优化`;
    }
    if (count > 0) {
      return `质检发现 ${count} 项待优化，可直接按清单一键修复`;
    }
    return '本段存在质检提示，可一键自动修复或忽略放行';
  });

  watch(activeQcDiagItems, (items) => {
    selectedQcDiagIds.value = items.map((it) => it.id);
    qcDiagExpanded.value = false;
  }, { immediate: true });

  function toggleQcDiagItem(id) {
    if (selectedQcDiagIds.value.includes(id)) {
      selectedQcDiagIds.value = selectedQcDiagIds.value.filter((x) => x !== id);
    } else {
      selectedQcDiagIds.value = [...selectedQcDiagIds.value, id];
    }
  }

  async function runFixSelectedQcIssues() {
    if (!activeScene.value || busy.value) return;
    const chosen = activeQcDiagItems.value.filter((it) => selectedQcDiagIds.value.includes(it.id));
    const lines = chosen.map((it, i) => `${i + 1}. ${it.fixInstruction || it.text}`);
    const instruction = lines.length > 0
      ? `请仅针对以下质检清单精准修复，保留其余正常镜头与道具造型：\n${lines.join('\n')}`
      : '请根据上一轮质检反馈修复本段构图、居中与动作问题，保留原有正常镜头。';
    await runRegenerateSceneCode(true, instruction);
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

  const kbBlocked = computed(() => useKnowledgeBase.value && knowledgeSourceCount.value === 0);
  const canCreateProject = computed(() => !kbBlocked.value && createForm.topic.trim().length > 0);

  const articleOptions = computed(() =>
    (wb.state?.items || []).map((it) => ({ label: it.title || it.id, value: it.id }))
  );
  const projectSelectOptions = computed(() =>
    projects.value.map((p) => ({ label: `${p.aspectRatio === '9:16' ? '[9:16] ' : ''}${p.title || p.topic}`, value: p.id }))
  );
  const styleSelectOptions = computed(() => [
    { label: 'AI 自动匹配', value: '' },
    ...styles.value.map((s) => ({ label: s.name, value: s.id })),
  ]);
  const bgmSelectOptions = computed(() => {
    const list = bgmTracks.value.map((b) => ({ label: `${b.name} (${b.bpm} BPM)`, value: b.id }));
    return list.length ? list : [{ label: '极简鼓点 · 科技律动 (120 BPM)', value: 'pulse-minimal-120' }];
  });
  const fullPreviewVideoUrl = computed(() =>
    activeProject.value?.outputVideoUrl || activeProject.value?.previewVideoUrl || ''
  );
  const allScenesHavePreview = computed(() =>
    scenes.value.length > 0 && scenes.value.every((s) => Boolean(s.previewClipUrl || s.renderedClipUrl))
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

  function formatShotType(st) {
    const map = {
      hook_title: '开场引入',
      hero_demo: '核心演示',
      split_compare: '对照实验',
      data_reveal: '规律揭示',
      finale_punch: '定格收尾',
    };
    return map[st] || '';
  }

  function formatDrawMode(sub) {
    if (!sub) return '动作';
    if (sub.drawMode === 'blank' || sub.mode === 'center_blank') return '留白';
    const map = {
      concrete_action: '动作',
      camera_zoom: '运镜',
      mass_simulation: '群聚',
      diagram: '示意',
      schematic: '示意',
      transition: '转场',
      hero_reveal: '揭示',
      compare: '对照',
    };
    return map[sub.drawMode] || '动作';
  }

  function formatCueRange(sub) {
    const s = Number(sub?.startSec || 0).toFixed(1);
    const e = Number(sub?.endSec || 0).toFixed(1);
    return `${s}s–${e}s`;
  }

  function formatCueTag(sub) {
    const s = Number(sub?.startSec || 0).toFixed(1);
    const e = Number(sub?.endSec || 0).toFixed(1);
    return `[${s}s-${e}s]`;
  }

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
    activePlayingCueIndex.value >= 0 ? sceneEdit.subtitles[activePlayingCueIndex.value] : null
  );

  const commonInstructionPlaceholder = computed(() =>
    selectedCueItems.value.length > 0
      ? '输入选中片段的统一修改要求（可选）'
      : '输入本段画面修改要求'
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
    if (common) {
      lines.push(`公共修改要求：${common}`);
    }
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
      selectedCueIndices.value = [];
    } else {
      selectedCueIndices.value = sceneEdit.subtitles.map((_, idx) => idx);
    }
  }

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
    if (!valid.has(selectedVlmKey.value)) {
      selectedVlmKey.value = '';
    }
  });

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
    sceneEdit.subtitles = Array.isArray(sc.subtitles)
      ? sc.subtitles.map((s) => ({ ...s }))
      : [];
    if (switchedScene) {
      clearSelectedCues();
      rewriteInstruction.value = '';
      videoCurrentTime.value = -1;
      pendingSeekSec.value = null;
      versionHistoryOpen.value = false;
      previewingHistoryIndex.value = null;
      inspectorTab.value = sc.codeContent ? 'tweak' : 'script';
    } else if (previewingHistoryIndex.value != null && (!Array.isArray(sc.codeHistory) || previewingHistoryIndex.value >= sc.codeHistory.length)) {
      previewingHistoryIndex.value = null;
    }
  });

  watch(activeProjectId, () => {
    previewingHistoryIndex.value = null;
  });

  watch(
    () => [wb.auth?.user?.id, wb.page?.value],
    ([uid, page]) => {
      if (uid && page === 'video') {
        bootstrapVideoStudio();
      }
    }
  );

  function formatSceneStatus(st) {
    const map = {
      DRAFT: '草稿',
      TIMING_READY: '待预览',
      CODE_READY: '预览就绪',
      QC_WARN: '质检告警',
      QC_FAILED: '失败',
      RENDERED: '已渲染',
    };
    return map[st] || st || '草稿';
  }

  async function bootstrapVideoStudio() {
    if (wb.authRequired?.value) return;
    try {
      const [stRes, bgmRes, projRes, activeRes] = await Promise.all([
        wb.request('/api/video/styles').catch(() => ({ styles: [], knowledgeSourceCount: 0 })),
        wb.request('/api/video/bgm').catch(() => ({ tracks: [] })),
        wb.request('/api/video/projects').catch(() => ({ projects: [], knowledgeSourceCount: 0 })),
        wb.request('/api/video/jobs/active').catch(() => ({ activeJob: null })),
      ]);
      styles.value = stRes.styles || [];
      knowledgeSourceCount.value = Number(stRes.knowledgeSourceCount ?? projRes.knowledgeSourceCount ?? 0);
      bgmTracks.value = bgmRes.tracks || [];
      projects.value = projRes.projects || [];
      if (createForm.audioMode === 'beat_sync' && !createForm.bgmId && bgmTracks.value.length) {
        createForm.bgmId = bgmTracks.value[0].id;
        onBgmChange(createForm.bgmId);
      }
      if (activeRes?.activeJob?.id) {
        void resumeRecoveredVideoJob(activeRes.activeJob, { focusTarget: false });
      }
    } catch (err) {
      errorMsg.value = err.message;
    }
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
      await loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId });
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
          await loadProjectDetail(projectId, { preserveError: !succeeded, targetSceneId: sceneId || activeSceneId.value });
        }
      } catch {
        // ignore refresh error
      }
    }
  }

  function onImportArticle(itemId) {
    importItemId.value = itemId;
    const item = (wb.state?.items || []).find((x) => x.id === itemId);
    if (!item) return;
    createForm.topic = item.title || '';
    createForm.referenceText = (item.body || '').slice(0, 2000);
  }

  function onAudioModeChange(mode) {
    createForm.audioMode = mode;
    if (mode === 'beat_sync') {
      if (!createForm.bgmId) {
        createForm.bgmId = bgmTracks.value[0]?.id || 'pulse-minimal-120';
      }
      onBgmChange(createForm.bgmId);
    } else {
      createForm.bgmId = '';
    }
  }

  function onBgmChange(id) {
    const found = bgmTracks.value.find((b) => b.id === id);
    createForm.bgmBpm = found?.bpm || 120;
    createForm.bgmBeatOffsetMs = found?.beatOffsetMs || 0;
  }

  function triggerBgmUpload() {
    bgmFileInputRef.value?.click();
  }

  async function onBgmFileSelected(event) {
    const file = event.target?.files?.[0];
    if (event.target) event.target.value = '';
    if (!file) return;
    errorMsg.value = '';
    busyAction.value = 'upload_bgm';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await wb.request('/api/video/bgm/upload', {
        method: 'POST',
        body: fd,
      });
      if (res.track) {
        bgmTracks.value = [res.track, ...bgmTracks.value.filter((t) => t.id !== res.track.id)];
        createForm.bgmId = res.track.id;
        createForm.bgmBpm = res.track.bpm || 120;
        createForm.bgmBeatOffsetMs = res.track.beatOffsetMs || 0;
        wb.notify?.({ type: 'success', title: `已导入配乐「${res.track.name}」（${res.track.bpm} BPM）` });
      }
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  function triggerStyleFileUpload() {
    styleFileInputRef.value?.click();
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

  function onProjectSelect(projectId) {
    if (!projectId) {
      startNewProject();
      return;
    }
    loadProjectDetail(projectId);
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
    clearSelectedCues();
    rewriteInstruction.value = '';
    videoCurrentTime.value = -1;
    pendingSeekSec.value = null;
    exportFps.value = 60;
    conceptsWorldPreset.value = 'nocturne';
    conceptsVisualBible.value = '';
    conceptsDirectionHint.value = '';
    conceptsTargetDurationSec.value = 0;
    conceptMetaphorsDraft.value = [];
    conceptsMeta.oneLineThesis = '';
    conceptsMeta.ahaMoment = '';
    errorMsg.value = '';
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

  async function loadProjectDetail(projectId, { preserveError = false, targetSceneId = '' } = {}) {
    if (!projectId) return;
    if (!preserveError) errorMsg.value = '';
    try {
      const data = await wb.request(`/api/video/projects/${projectId}`);
      activeProjectId.value = projectId;
      activeProject.value = data.project;
      syncConceptsFromProject(data.project);
      scenes.value = data.scenes || [];
      const matchedTarget = targetSceneId && scenes.value.some((s) => s.id === targetSceneId);
      activeSceneId.value = matchedTarget ? targetSceneId : (scenes.value[0]?.id || '');
      exportFps.value = data.project?.targetFps === 30 ? 30 : 60;
      const hasFullVideo = Boolean(data.project?.outputVideoUrl || data.project?.previewVideoUrl);
      if (scenes.value.length === 0) {
        studioStep.value = 'concepts';
      } else if (hasFullVideo) {
        studioStep.value = 'export';
      } else if (Boolean(scenes.value[0]?.previewClipUrl)) {
        studioStep.value = 'sample';
      } else {
        studioStep.value = 'storyboard';
      }
      if (matchedTarget && (studioStep.value === 'concepts' || studioStep.value === 'storyboard')) {
        studioStep.value = 'sample';
      }
      previewTab.value = (matchedTarget || !hasFullVideo) ? 'scene' : 'full';
    } catch (err) {
      errorMsg.value = err.message;
    }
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
        targetFps: exportFps.value,
        aspectRatio: '16:9',
        contentTrack: 'auto',
        visualMode: createForm.visualMode,
        targetDurationSec: createForm.targetDurationSec,
        directionHint,
        worldPreset: createForm.styleId ? 'nocturne' : '',
        bgmId: createForm.audioMode === 'beat_sync' ? (createForm.bgmId || '') : '',
        bgmBpm: createForm.bgmBpm,
        bgmBeatOffsetMs: createForm.bgmBeatOffsetMs,
      },
    });
    return created.project;
  }

  async function createAndFindConcepts() {
    if (!canCreateProject.value) return;
    errorMsg.value = '';
    busyAction.value = 'concepts';
    try {
      const proj = await createBaseProject();
      // Attach immediately so a transient /concepts failure retries on this project instead of spawning zombies
      projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = proj;
      syncConceptsFromProject(proj);
      scenes.value = [];
      studioStep.value = 'concepts';

      const signal = beginSyncVideoProgress('正在规划分镜结构…', {
        label: '视频结构规划',
        projectId: proj.id,
      });
      const res = await wb.request(`/api/video/projects/${proj.id}/concepts`, {
        method: 'POST',
        body: {
          knowledgeMode: proj.knowledgeMode,
          targetDurationSec: createForm.targetDurationSec,
        },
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
      endVideoProgress();
      busyAction.value = '';
    }
  }

  async function runGenerateConcepts() {
    if (!activeProject.value) return;
    errorMsg.value = '';
    busyAction.value = 'concepts';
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
        ? (lockedCards.length > 0
            ? `保留 ${lockedCards.length} 项，按新方向调整其余段落…`
            : '正在按新方向调整主线与段落…')
        : (lockedCards.length > 0
            ? `保留 ${lockedCards.length} 项，重新规划其余段落…`
            : '正在重新规划分镜结构…');
      const signal = beginSyncVideoProgress(
        progressText,
        {
          label: '视频结构规划',
          projectId: activeProject.value.id,
        }
      );
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
        method: 'POST',
        body: {
          knowledgeMode: activeProject.value.knowledgeMode,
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
      endVideoProgress();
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
    if (!activeProject.value) return;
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
    if (!activeProject.value) return;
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
        {
          label: '视频分镜策划',
          projectId: activeProject.value.id,
        },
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
      if (pendingHint) {
        conceptsDirectionHint.value = '';
      }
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
    if (!canCreateProject.value) return;
    errorMsg.value = '';
    busyAction.value = 'storyboard';
    try {
      const proj = await createBaseProject();
      // Attach immediately so retry after /storyboard error reuses the same project
      projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
      activeProjectId.value = proj.id;
      activeProject.value = proj;
      syncConceptsFromProject(proj);
      scenes.value = [];
      studioStep.value = 'concepts';

      const signal = beginSyncVideoProgress('正在调用模型策划分镜剧本…', {
        label: '视频分镜策划',
        projectId: proj.id,
      });
      const sb = await wb.request(`/api/video/projects/${proj.id}/storyboard`, {
        method: 'POST',
        body: {
          knowledgeMode: proj.knowledgeMode,
          skipConcepts: true,
          targetDurationSec: createForm.targetDurationSec,
        },
        signal,
      });
      const enrichedProj = sb.project || {
        ...proj,
        factBundle: sb.factBundle || proj.factBundle || {},
        status: 'STORYBOARD_READY',
      };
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
    if (!activeProject.value) {
      await createAndGenerateStoryboard();
      return;
    }
    errorMsg.value = '';
    busyAction.value = 'storyboard';
    try {
      const signal = beginSyncVideoProgress('正在重新策划分镜剧本…', {
        label: '视频分镜策划',
        projectId: activeProject.value.id,
      });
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

  async function saveActiveScene() {
    if (!activeScene.value) return;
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
      if (sceneEdit.subtitles.length) {
        body.subtitles = sceneEdit.subtitles;
      }
      const hadGeneratedCode = Boolean(activeScene.value?.codeContent);
      const res = await wb.request(`/api/video/scenes/${activeScene.value.id}`, {
        method: 'PUT',
        body,
      });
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

  const sceneVideoRef = ref(null);
  const pendingSeekSec = ref(null);

  function extractStartSecFromInstruction(text) {
    const m = String(text || '').match(/(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?/i);
    if (!m) return null;
    const start = Number(m[1]);
    return Number.isFinite(start) && start >= 0 ? start : null;
  }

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
    if (Number.isFinite(t)) {
      videoCurrentTime.value = t;
    }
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

  async function runRegenerateSceneCode(preserveExistingCode = true, instructionOverride = null) {
    if (!activeScene.value || !activeProject.value) return;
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
          {
            label: preserveExistingCode && ins ? '视频单段代码精修' : '视频单段代码生成',
            projectId,
            sceneId,
          }
        );
        await loadProjectDetail(projectId, { preserveError: false, targetSceneId: sceneId });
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
        try {
          await loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId });
        } catch {
          // Keep the primary error message visible
        }
      }
    }
  }

  async function runPreviewSceneOnly(previewFps = 30) {
    if (!activeScene.value) return;
    const sceneId = activeScene.value.id;
    clearErrorState();
    busyAction.value = 'preview_only';
    try {
      const signal = beginSyncVideoProgress(`正在重新渲染 ${previewFps}fps 预览…`, {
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
      endVideoProgress();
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
      wb.notify?.({
        type: 'warning',
        title: '请先选择一个多模态视觉模型（VLM），再开始看图精修',
      });
      return;
    }
    const focusText = vlmRefineFocusInput.value.trim();
    vlmRefineModalOpen.value = false;
    await runVlmRefineScene(focusText);
  }

  async function runVlmRefineScene(focusOverride = null) {
    if (!activeScene.value || !activeProject.value) return;
    if (!selectedVlmKey.value) {
      vlmRefineModalOpen.value = true;
      wb.notify?.({
        type: 'warning',
        title: '请先选择一个多模态视觉模型（VLM），再点击「开始 VLM 看图精修」',
      });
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
        finalRes = (await awaitVideoJob(res.jobId, lockedCueIndices.length
          ? `VLM 正在审阅已选 ${lockedCueIndices.length} 句画面并定点精修…`
          : 'VLM 正在审阅 6 帧无字幕拼图并定点精修造型与构图…', {
          label: '视频VLM看图精修',
          projectId,
          sceneId,
        })) || res;
        await loadProjectDetail(projectId, { preserveError: false, targetSceneId: sceneId });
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
        try {
          await loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId });
        } catch {
        }
      }
    }
  }

  async function runRecoveryAction(actionKey) {
    if (actionKey === 'open_ai_settings') {
      wb.openSettings?.('ai');
    } else if (actionKey === 'open_settings') {
      settingsDrawerOpen.value = true;
    } else if (actionKey === 'optimize_perf') {
      await runOptimizeScenePerformance();
    } else if (actionKey === 'preview_15fps') {
      await runPreviewSceneOnly(15);
    } else if (actionKey === 'full_rewrite') {
      await runRegenerateSceneCode(false);
    } else if (actionKey === 'resume_all') {
      await runGenerateAllScenes();
    } else if (actionKey === 'retry_partial') {
      await runRegenerateSceneCode(true);
    } else if (actionKey === 'rollback_prev') {
      await runRollbackSceneCode(0);
    }
  }

  async function runRollbackSceneCode(historyIndex = 0) {
    if (!activeScene.value) return;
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
    if (!activeScene.value) return;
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
      // Fallback to snapshot polling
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

  async function runGenerateFirstSample() {
    if (!activeProject.value) return;
    const projectId = activeProject.value.id;
    errorMsg.value = '';
    busyAction.value = 'gen_sample';
    let succeeded = false;
    try {
      const res = await wb.request(`/api/video/projects/${projectId}/generate-all-scenes`, {
        method: 'POST',
        body: { sampleOnly: true, force: false, async: true, ...buildVlmBodyFields() },
      });
      if (res.async && res.jobId) {
        await awaitVideoJob(res.jobId, '正在生成第 1 段样片代码、6 帧拼图与预览…', {
          label: '视频首段样片生成',
          projectId,
          sceneId: scenes.value[0]?.id || '',
        });
      }
      succeeded = true;
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止生成第 1 段样片' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      try {
        await loadProjectDetail(projectId, { preserveError: !succeeded, targetSceneId: scenes.value[0]?.id || '' });
        previewTab.value = 'scene';
        if (succeeded) {
          wb.notify?.({ type: 'success', title: '第 1 段样片已就绪，请检查视频与 6 帧拼图后决定放行' });
        }
      } catch {
      }
    }
  }

  async function approveAndGenerateAll() {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'approve_sample';
    try {
      const appRes = await wb.request(`/api/video/projects/${activeProject.value.id}/sample-approve`, {
        method: 'POST',
        body: {},
      });
      if (appRes.project) activeProject.value = appRes.project;
      await runGenerateAllScenes();
    } catch (err) {
      errorMsg.value = err.message;
      busyAction.value = '';
    }
  }

  async function runGenerateAllScenes() {
    if (!activeProject.value) return;
    const projectId = activeProject.value.id;
    errorMsg.value = '';
    busyAction.value = 'gen_all';
    let succeeded = false;
    try {
      const res = await wb.request(`/api/video/projects/${projectId}/generate-all-scenes`, {
        method: 'POST',
        body: { force: false, async: true, ...buildVlmBodyFields() },
      });
      if (res.async && res.jobId) {
        await awaitVideoJob(res.jobId, '正在生成剩余段落并无损瞬拼整片预览…', {
          label: '视频全片并发生成',
          projectId,
        });
      } else if (Array.isArray(res.scenes)) {
        scenes.value = res.scenes;
      }
      succeeded = true;
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止全片生成，已生成的段落已保留' });
      } else {
        lastFailedAction.value = 'gen_all';
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      try {
        await loadProjectDetail(projectId, { preserveError: !succeeded });
        if (succeeded && (activeProject.value?.previewVideoUrl || activeProject.value?.outputVideoUrl)) {
          previewTab.value = 'full';
          wb.notify?.({ type: 'success', title: `全部 ${scenes.value.length} 段与整片预览已就绪` });
        }
      } catch {
      }
    }
  }

  async function runBuildFullPreview() {
    if (!activeProject.value) return;
    errorMsg.value = '';
    busyAction.value = 'preview_full';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/preview-full`, {
        method: 'POST',
        body: {},
      });
      if (res.project) {
        activeProject.value = res.project;
      } else if (res.previewVideoUrl) {
        activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
      }
      if (Array.isArray(res.scenes) && res.scenes.length) {
        scenes.value = res.scenes;
      }
      previewTab.value = 'full';
      wb.notify?.({ type: 'success', title: '整片 30fps 预览已拼接完成' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  function triggerFileDownload(url, filename) {
    if (!url) return;
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  async function onExportMenuSelect(key) {
    if (key === 'export_60') {
      exportFps.value = 60;
      await runRenderProject(60);
    } else if (key === 'export_30') {
      exportFps.value = 30;
      await runRenderProject(30);
    } else if (key === 'export_silent_30') {
      await runRenderProject(30, 'silent');
    } else if (key === 'export_silent_nosub_30') {
      await runRenderProject(30, 'silent', true);
    } else if (key === 'download_mp4') {
      triggerFileDownload(activeProject.value?.outputVideoUrl, 'ordo-video-1080p.mp4');
    } else if (key === 'download_srt') {
      triggerFileDownload(activeProject.value?.outputSrtUrl, 'ordo-video.srt');
    }
  }

  async function runSwitchProjectStyle(newStyleId) {
    if (!activeProject.value) return;
    errorMsg.value = '';
    busyAction.value = 'switch_style';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/style`, {
        method: 'PUT',
        body: {
          styleId: newStyleId || '',
          previewSceneId: activeScene.value?.id || '',
        },
      });
      activeProject.value = res.project;
      scenes.value = res.scenes || scenes.value;
      const staleCount = scenes.value.filter((sc) => Boolean(sc?.qcReport?.previewStyleStale)).length;
      if (res.previewWarning) {
        wb.notify?.({ type: 'warning', title: res.previewWarning });
      } else if (staleCount > 0) {
        wb.notify?.({ type: 'success', title: `风格已切换，其余 ${staleCount} 段已标待刷新（点「整片预览」会自动统一重绘）` });
      } else {
        wb.notify?.({ type: 'success', title: '风格已切换' });
      }
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runRenderProject(fpsOverride, audioModeOverride = '', hideSubtitles = false) {
    if (!activeProject.value) return;
    const targetFps = (fpsOverride === 30 || fpsOverride === 60) ? fpsOverride : exportFps.value;
    const isSilent = audioModeOverride === 'silent';
    const isNoSubSilent = isSilent && Boolean(hideSubtitles);
    if (!isSilent) exportFps.value = targetFps;
    errorMsg.value = '';
    busyAction.value = 'render';
    try {
      const reqBody = { fps: targetFps, async: true, ...buildVlmBodyFields() };
      if (isSilent) reqBody.audioModeOverride = 'silent';
      if (hideSubtitles) reqBody.hideSubtitles = true;
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/render`, {
        method: 'POST',
        body: reqBody,
      });
      let finalResult = res;
      if (res.async && res.jobId) {
        finalResult = (await awaitVideoJob(
          res.jobId,
          isNoSubSilent
            ? '正在导出无字幕纯静音 MP4（剪映二创）…'
            : (isSilent ? '正在导出纯静音 MP4（剪映后期）…' : `正在导出 ${targetFps}fps MP4 成片…`),
          {
            label: isNoSubSilent ? '无字幕纯静音视频导出' : (isSilent ? '纯静音视频导出' : '视频成片导出'),
            projectId: activeProject.value.id,
          },
        )) || res;
      }
      const isSilentVariant = isSilent || Boolean(hideSubtitles) || Boolean(finalResult?.silentExport);
      await loadProjectDetail(activeProject.value.id, {
        preserveError: false,
        targetSceneId: isSilentVariant ? activeSceneId.value : '',
      });
      if (!isSilentVariant) {
        previewTab.value = 'full';
      }
      const downloadUrl = isSilentVariant
        ? (finalResult?.outputVideoUrl || activeProject.value?.outputVideoUrl)
        : (activeProject.value?.outputVideoUrl || finalResult?.outputVideoUrl);
      if (downloadUrl) {
        triggerFileDownload(
          downloadUrl,
          isNoSubSilent
            ? 'ordo-video-1080p-silent-nosub.mp4'
            : (isSilent ? 'ordo-video-1080p-silent.mp4' : `ordo-video-1080p-${targetFps}fps.mp4`),
        );
      }
      wb.notify?.({
        type: 'success',
        title: isNoSubSilent
          ? '无字幕纯静音 MP4 已导出（未覆盖主成片）'
          : (isSilent ? '纯静音 MP4 已导出（未覆盖主成片）' : `MP4 已导出 (${targetFps}fps)`),
      });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止 MP4 导出' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
    }
  }

  async function runDeleteActiveProject() {
    if (!activeProject.value) return;
    const ok = wb.confirmAction
      ? await wb.confirmAction({
          title: '删除视频项目',
          content: `确认删除「${activeProject.value.title || activeProject.value.topic}」及其所有段落吗？此操作不可撤销。`,
          positiveText: '确认删除',
          type: 'error',
        })
      : window.confirm('确认删除当前视频项目？');
    if (!ok) return;
    errorMsg.value = '';
    busyAction.value = 'delete_project';
    try {
      const pid = activeProject.value.id;
      await wb.request(`/api/video/projects/${pid}`, { method: 'DELETE' });
      projects.value = projects.value.filter((p) => p.id !== pid);
      startNewProject();
      wb.notify?.({ type: 'success', title: '项目已删除' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runDeleteBgm(bgmId) {
    if (!bgmId) return;
    errorMsg.value = '';
    busyAction.value = 'delete_bgm';
    try {
      await wb.request(`/api/video/bgm/${bgmId}`, { method: 'DELETE' });
      bgmTracks.value = bgmTracks.value.filter((b) => b.id !== bgmId);
      if (createForm.bgmId === bgmId) {
        createForm.bgmId = '';
        createForm.bgmBpm = 120;
        createForm.bgmBeatOffsetMs = 0;
      }
      wb.notify?.({ type: 'success', title: '配乐已删除' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runDeleteStyle(styleId) {
    if (!styleId) return;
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
    if (activeProject.value) {
      await runSwitchProjectStyle(styleId);
    } else {
      createForm.styleId = styleId;
    }
  }

  function openStyleModal() {
    importedStyle.value = null;
    importedAdaptNotes.value = [];
    stylePreviewResult.previewFrameUrl = '';
    stylePreviewResult.previewClipUrl = '';
    styleModalOpen.value = true;
  }

  async function runImportStyle() {
    errorMsg.value = '';
    busyAction.value = 'compile_style';
    try {
      const signal = beginSyncVideoProgress('正在调用模型编译自定义风格…', {
        label: '视频风格编译',
        projectId: activeProjectId.value || '',
      });
      const res = await wb.request('/api/video/styles/import', {
        method: 'POST',
        body: {
          name: styleImportForm.name.trim() || '自定义风格',
          rawInput: styleImportForm.rawInput.trim(),
        },
        signal,
      });
      importedStyle.value = res.style;
      importedAdaptNotes.value = res.adaptNotes || [];
      styles.value = [res.style, ...styles.value.filter((s) => s.id !== res.style.id)];
      wb.notify?.({ type: 'success', title: '风格编译完成' });
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止风格编译' });
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
    }
  }

  async function saveEditedStyle() {
    if (!importedStyle.value) return;
    busyAction.value = 'compile_style';
    try {
      const res = await wb.request(`/api/video/styles/${importedStyle.value.id}`, {
        method: 'PUT',
        body: {
          name: importedStyle.value.name,
          compiledStyleMarkdown: importedStyle.value.compiledStyleMarkdown,
        },
      });
      importedStyle.value = res.style;
      wb.notify?.({ type: 'success', title: '风格已更新' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runPreviewImportedStyle() {
    if (!importedStyle.value) return;
    busyAction.value = 'preview_style';
    try {
      const res = await wb.request(`/api/video/styles/${importedStyle.value.id}/preview`, {
        method: 'POST',
        body: {},
      });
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

  watch(() => wb.videoReturnRequest?.value, async (req) => {
    if (!req) return;
    if (req.projectId && activeProjectId.value !== req.projectId) {
      await loadProjectDetail(req.projectId, { preserveError: true, targetSceneId: req.sceneId || '' });
    } else if (req.sceneId && activeSceneId.value !== req.sceneId && scenes.value.some((s) => s.id === req.sceneId)) {
      activeSceneId.value = req.sceneId;
      if (studioStep.value === 'concepts' || studioStep.value === 'storyboard') {
        studioStep.value = 'sample';
      }
      previewTab.value = 'scene';
    }
    if (req.jobId && !jobProgress.active) {
      try {
        const snap = await wb.request(`/api/video/jobs/${encodeURIComponent(req.jobId)}`);
        const job = snap?.job;
        if (job && !['DONE', 'FAILED', 'CANCELLED'].includes(job.status)) {
          void resumeRecoveredVideoJob({
            ...job,
            taskLabel: req.label || job.taskLabel || '视频制作任务',
          }, { focusTarget: false });
        }
      } catch {
        // ignore if job no longer exists
      }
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
    } catch {
      // ignore refresh error
    }
  });

  onMounted(() => {
    bootstrapVideoStudio();
  });

  function setBgmFileInput(el) { bgmFileInputRef.value = el; }
  function setStyleFileInput(el) { styleFileInputRef.value = el; }
  function setSceneVideoEl(el) { sceneVideoRef.value = el; }

  return reactive({
    setBgmFileInput,
    setStyleFileInput,
    setSceneVideoEl,
    busyAction,
    busy,
    errorMsg,
    lastFailedAction,
    versionHistoryOpen,
    previewingHistoryIndex,
    jobProgress,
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
    selectedCueIndices,
    cueInstructions,
    videoCurrentTime,
    exportFps,
    importItemId,
    selectedVlmKey,
    useKnowledgeBase,
    createForm,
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
    sceneEdit,
    rewriteInstruction,
    styleModalOpen,
    vlmRefineModalOpen,
    vlmRefineFocusInput,
    qcDiagExpanded,
    selectedQcDiagIds,
    styleImportForm,
    importedStyle,
    importedAdaptNotes,
    stylePreviewResult,
    audioModeOptions,
    segmentVisualModeOptions,
    visualModeOptions,
    targetDurationOptions,
    getStyleSwatchBg,
    getStyleSwatchCard,
    getStyleSwatchInk,
    getStyleSwatchAccent,
    isLandscapeCinema,
    activeScene,
    firstSceneHasPreview,
    activeVisualBible,
    customStyles,
    activeStyleName,
    activePreviewSnapshot,
    displayedPreviewClipUrl,
    displayedContactSheetUrl,
    displayedBlindContactSheetUrl,
    displayedPreviewFrames,
    hasContactSheet,
    vlmSelectOptions,
    buildVlmBodyFields,
    activeScenePreviewWarning,
    activeSceneVlmDegraded,
    activeSceneVlmDegradedReason,
    errorRecoveryActions,
    clearErrorState,
    formatShortTime,
    isCancelledError,
    beginSyncVideoProgress,
    endVideoProgress,
    stopActiveVideoTask,
    selectVersionForPreview,
    formatPlainQcText,
    activeQcDiagItems,
    showCompactQcDiagBar,
    qcDiagHeadline,
    toggleQcDiagItem,
    runFixSelectedQcIssues,
    dismissActiveSceneQc,
    kbBlocked,
    canCreateProject,
    articleOptions,
    projectSelectOptions,
    styleSelectOptions,
    bgmSelectOptions,
    fullPreviewVideoUrl,
    allScenesHavePreview,
    exportDropdownOptions,
    formatShotType,
    formatDrawMode,
    formatCueRange,
    formatCueTag,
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
    syncConceptsFromProject,
    formatSceneStatus,
    bootstrapVideoStudio,
    resumeRecoveredVideoJob,
    onImportArticle,
    onAudioModeChange,
    onBgmChange,
    triggerBgmUpload,
    onBgmFileSelected,
    triggerStyleFileUpload,
    onStyleFileSelected,
    onProjectSelect,
    startNewProject,
    focusStoryboardStep,
    focusFirstSample,
    openFullPreviewTab,
    addMetaphor,
    removeMetaphor,
    loadProjectDetail,
    createBaseProject,
    createAndFindConcepts,
    runGenerateConcepts,
    restoreConceptHistory,
    runSaveConcepts,
    confirmConceptsAndStoryboard,
    createAndGenerateStoryboard,
    handleStoryboardAction,
    saveActiveScene,
    pendingSeekSec,
    extractStartSecFromInstruction,
    seekToCue,
    onSceneVideoTimeUpdate,
    onSceneVideoLoaded,
    runRegenerateSceneCode,
    runPreviewSceneOnly,
    runOptimizeScenePerformance,
    openVlmRefineModal,
    submitVlmRefineFromModal,
    runVlmRefineScene,
    runRecoveryAction,
    runRollbackSceneCode,
    runDeleteSceneVersion,
    awaitVideoJob,
    runGenerateFirstSample,
    approveAndGenerateAll,
    runGenerateAllScenes,
    runBuildFullPreview,
    triggerFileDownload,
    onExportMenuSelect,
    runSwitchProjectStyle,
    runRenderProject,
    runDeleteActiveProject,
    runDeleteBgm,
    runDeleteStyle,
    selectAndCloseStyle,
    openStyleModal,
    runImportStyle,
    saveEditedStyle,
    runPreviewImportedStyle,
    useImportedStyle,
  });
}
