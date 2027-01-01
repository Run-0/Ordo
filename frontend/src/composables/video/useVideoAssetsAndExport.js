import { ref } from 'vue';
import { isCancelledError, triggerFileDownload } from './videoStudioConstants.js';
import { useVideoStyleImport } from './useVideoStyleImport.js';
import { BUILTIN_BGM_ID_SET } from './useVideoAudioPreview.js';

export function useVideoAssetsAndExport(ctx) {
  const {
    wb,
    busy,
    busyAction,
    errorMsg,
    lastFailedAction,
    styles,
    bgmTracks,
    projects,
    activeProjectId,
    activeProject,
    scenes,
    activeSceneId,
    activeScene,
    previewTab,
    exportFps,
    createForm,
    buildVlmBodyFields,
    beginSyncVideoProgress,
    endVideoProgress,
    awaitVideoJob,
  } = ctx;

  const bgmFileInputRef = ref(null);
  function setBgmFileInput(el) { bgmFileInputRef.value = el; }

  function onBgmChange(id) {
    const found = bgmTracks.value.find((b) => b.id === id);
    createForm.bgmBpm = found?.bpm || 120;
    createForm.bgmBeatOffsetMs = found?.beatOffsetMs || 0;
  }

  function isKnownBgmId(id) {
    if (!id) return false;
    return BUILTIN_BGM_ID_SET.has(id) || bgmTracks.value.some((b) => b.id === id);
  }

  function onAudioModeChange(mode) {
    const prevMode = createForm.audioMode;
    createForm.audioMode = mode;
    if (mode === 'beat_sync') {
      if (!isKnownBgmId(createForm.bgmId)) {
        createForm.bgmId = bgmTracks.value[0]?.id || 'pulse-minimal-120';
      }
      onBgmChange(createForm.bgmId);
    } else if (mode === 'narrated') {
      if (prevMode === 'beat_sync' || !isKnownBgmId(createForm.bgmId)) {
        createForm.bgmId = '';
      } else {
        onBgmChange(createForm.bgmId);
      }
    } else {
      createForm.bgmId = '';
    }
  }

  function triggerBgmUpload() {
    bgmFileInputRef.value?.click();
  }

  async function onBgmFileSelected(event) {
    const file = event.target?.files?.[0];
    if (event.target) event.target.value = '';
    if (!file || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'upload_bgm';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await wb.request('/api/video/bgm/upload', { method: 'POST', body: fd });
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

  async function runGenerateFirstSample() {
    if (!activeProject.value || busy.value) return;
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
        await ctx.loadProjectDetail(projectId, { preserveError: !succeeded, targetSceneId: scenes.value[0]?.id || '' });
        previewTab.value = 'scene';
        if (succeeded) {
          wb.notify?.({ type: 'success', title: '第 1 段样片已就绪，请检查视频与 6 帧拼图后决定放行' });
        }
      } catch { /* ignore */ }
    }
  }

  function createBatchSceneRefresher(projectId) {
    let lastCompleted = 0;
    let refreshing = false;
    let pending = false;
    const triggerRefresh = () => {
      if (refreshing || activeProjectId.value !== projectId) { pending = true; return; }
      refreshing = true;
      pending = false;
      void wb.request(`/api/video/projects/${projectId}`).then((data) => {
        if (activeProjectId.value !== projectId) return;
        if (Array.isArray(data?.scenes)) scenes.value = data.scenes;
        if (data?.project) activeProject.value = data.project;
      }).catch(() => {}).finally(() => {
        refreshing = false;
        if (pending && activeProjectId.value === projectId) { pending = false; triggerRefresh(); }
      });
    };
    return (evt) => {
      const doneCount = Number(evt?.data?.completedScene ?? evt?.result?.completedScene ?? 0);
      if (doneCount > lastCompleted) { lastCompleted = doneCount; triggerRefresh(); }
    };
  }

  async function runGenerateAllScenes({ bypassBusy = false, skipSampleGate = false } = {}) {
    if (!activeProject.value || (!bypassBusy && busy.value)) return;
    const projectId = activeProject.value.id;
    errorMsg.value = '';
    busyAction.value = 'gen_all';
    let succeeded = false;
    try {
      const res = await wb.request(`/api/video/projects/${projectId}/generate-all-scenes`, {
        method: 'POST',
        body: {
          force: false,
          async: true,
          ...(skipSampleGate ? { skipSampleGate: true } : {}),
          ...buildVlmBodyFields(),
        },
      });
      if (res.async && res.jobId) {
        await awaitVideoJob(res.jobId, '正在生成剩余段落并无损瞬拼整片预览…', {
          label: '视频全片并发生成',
          projectId,
          onProgress: createBatchSceneRefresher(projectId),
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
        await ctx.loadProjectDetail(projectId, { preserveError: !succeeded });
        if (succeeded && (activeProject.value?.previewVideoUrl || activeProject.value?.outputVideoUrl)) {
          previewTab.value = 'full';
          wb.notify?.({ type: 'success', title: `全部 ${scenes.value.length} 段与整片预览已就绪` });
        }
      } catch { /* ignore */ }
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
      await runGenerateAllScenes({ bypassBusy: true });
    } catch (err) {
      errorMsg.value = err.message;
      busyAction.value = '';
    }
  }

  async function runBuildFullPreview() {
    if (!activeProject.value || busy.value) return;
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
      if (Array.isArray(res.scenes) && res.scenes.length) scenes.value = res.scenes;
      previewTab.value = 'full';
      wb.notify?.({ type: 'success', title: '整片 30fps 预览已拼接完成' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runRenderProject(fpsOverride, audioModeOverride = '', hideSubtitles = false) {
    if (!activeProject.value || busy.value) return;
    const projectId = activeProject.value.id;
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
      const res = await wb.request(`/api/video/projects/${projectId}/render`, {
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
            projectId,
          },
        )) || res;
      }
      const isSilentVariant = isSilent || Boolean(hideSubtitles) || Boolean(finalResult?.silentExport);
      await ctx.loadProjectDetail(projectId, {
        preserveError: false,
        targetSceneId: isSilentVariant ? activeSceneId.value : '',
      });
      if (!isSilentVariant) previewTab.value = 'full';
      const downloadUrl = isSilentVariant
        ? (finalResult?.outputVideoUrl || '')
        : (activeProject.value?.outputVideoUrl || finalResult?.outputVideoUrl || '');
      if (isSilentVariant && !downloadUrl) {
        errorMsg.value = '纯静音导出未返回独立视频地址，已阻止误下载带声音主成片，请重试。';
        return;
      }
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

  async function runUpdateProjectSettings(patch = {}) {
    if (patch.targetFps === 30 || patch.targetFps === 60) exportFps.value = patch.targetFps;
    if (!activeProject.value || busy.value) return;
    const prevAudioMode = activeProject.value.audioMode ?? 'cinema_sfx';
    const nextAudioMode = patch.audioMode ?? prevAudioMode;
    const nextVoiceId = patch.voiceId ?? activeProject.value.voiceId ?? 'zh-CN-XiaoxiaoNeural';
    let nextBgmId = patch.bgmId !== undefined ? patch.bgmId : (activeProject.value.bgmId || '');
    if (nextAudioMode === 'beat_sync') {
      if (!isKnownBgmId(nextBgmId)) nextBgmId = bgmTracks.value[0]?.id || 'pulse-minimal-120';
    } else if (nextAudioMode === 'narrated') {
      if (patch.bgmId === undefined && prevAudioMode === 'beat_sync') {
        nextBgmId = '';
      } else if (nextBgmId && !isKnownBgmId(nextBgmId)) {
        nextBgmId = '';
      }
    } else {
      nextBgmId = '';
    }
    const foundTrack = nextBgmId ? bgmTracks.value.find((b) => b.id === nextBgmId) : null;
    const nextFps = (patch.targetFps === 30 || patch.targetFps === 60) ? patch.targetFps : exportFps.value;
    const nextSubtitleStyle = patch.subtitleStyle !== undefined
      ? patch.subtitleStyle
      : (activeProject.value?.factBundle?.subtitleStyle || 'cinematic_serif');

    errorMsg.value = '';
    busyAction.value = 'update_settings';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/settings`, {
        method: 'PUT',
        body: {
          audioMode: nextAudioMode,
          voiceId: nextVoiceId,
          bgmId: nextBgmId,
          bgmBpm: foundTrack?.bpm || activeProject.value.bgmBpm || 120,
          bgmBeatOffsetMs: foundTrack?.beatOffsetMs ?? activeProject.value.bgmBeatOffsetMs ?? 0,
          targetFps: nextFps,
          subtitleStyle: nextSubtitleStyle,
        },
      });
      if (res.project) {
        activeProject.value = res.project;
        exportFps.value = res.project.targetFps === 30 ? 30 : 60;
      }
      if (Array.isArray(res.scenes) && res.scenes.length) scenes.value = res.scenes;
      wb.notify?.({
        type: 'success',
        title: patch.subtitleStyle !== undefined
          ? '电影字幕样式已更新（预览与导出自动生效）'
          : (patch.audioMode !== undefined || patch.bgmId !== undefined
            ? '背景声音设置已更新（预览与后续导出将自动生效）'
            : `默认导出帧率已切换为 ${exportFps.value}fps`),
      });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runSwitchProjectStyle(newStyleId) {
    if (!activeProject.value || busy.value) return;
    errorMsg.value = '';
    busyAction.value = 'switch_style';
    try {
      const res = await wb.request(`/api/video/projects/${activeProject.value.id}/style`, {
        method: 'PUT',
        body: { styleId: newStyleId || '', previewSceneId: activeScene.value?.id || '' },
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

  async function runApplyProjectSettings(draft = {}) {
    if (draft.targetFps === 30 || draft.targetFps === 60) exportFps.value = draft.targetFps;
    if (!activeProject.value || busy.value) return;
    const projectId = activeProject.value.id;
    const prevAudioMode = activeProject.value.audioMode ?? 'cinema_sfx';
    const nextAudioMode = draft.audioMode ?? prevAudioMode;
    const nextVoiceId = draft.voiceId ?? activeProject.value.voiceId ?? 'zh-CN-XiaoxiaoNeural';
    let nextBgmId = draft.bgmId !== undefined ? draft.bgmId : (activeProject.value.bgmId || '');
    if (nextAudioMode === 'beat_sync') {
      if (!isKnownBgmId(nextBgmId)) nextBgmId = bgmTracks.value[0]?.id || 'pulse-minimal-120';
    } else if (nextAudioMode === 'narrated') {
      if (nextBgmId && !isKnownBgmId(nextBgmId)) nextBgmId = '';
    } else {
      nextBgmId = '';
    }
    const foundTrack = nextBgmId ? bgmTracks.value.find((b) => b.id === nextBgmId) : null;
    const nextFps = (draft.targetFps === 30 || draft.targetFps === 60) ? draft.targetFps : exportFps.value;
    const nextSubtitleStyle = draft.subtitleStyle !== undefined
      ? draft.subtitleStyle
      : (activeProject.value?.factBundle?.subtitleStyle || 'cinematic_serif');
    const nextStyleId = draft.styleId !== undefined ? (draft.styleId || '') : (activeProject.value.styleId || '');

    errorMsg.value = '';
    busyAction.value = 'apply_settings';
    let succeeded = false;
    let previewWarning = '';
    try {
      const res = await wb.request(`/api/video/projects/${projectId}/apply-settings`, {
        method: 'POST',
        body: {
          styleId: nextStyleId,
          subtitleStyle: nextSubtitleStyle,
          audioMode: nextAudioMode,
          voiceId: nextVoiceId,
          bgmId: nextBgmId,
          bgmBpm: foundTrack?.bpm || activeProject.value.bgmBpm || 120,
          bgmBeatOffsetMs: foundTrack?.beatOffsetMs ?? activeProject.value.bgmBeatOffsetMs ?? 0,
          targetFps: nextFps,
          previewSceneId: activeScene.value?.id || '',
          async: true,
        },
      });
      if (res.project) {
        activeProject.value = res.project;
        exportFps.value = res.project.targetFps === 30 ? 30 : 60;
      }
      if (Array.isArray(res.scenes) && res.scenes.length) scenes.value = res.scenes;

      if (res.async && res.jobId) {
        const finalRes = await awaitVideoJob(res.jobId, '正在应用项目设置并刷新预览…', {
          label: '项目设置与预览同步',
          projectId,
          sceneId: activeScene.value?.id || '',
        });
        previewWarning = String(finalRes?.previewWarning || '');
        await ctx.loadProjectDetail(projectId, {
          preserveError: false,
          targetSceneId: activeSceneId.value || activeScene.value?.id || '',
        });
      } else {
        previewWarning = String(res.previewWarning || '');
      }
      succeeded = true;
      const staleCount = scenes.value.filter((sc) => Boolean(sc?.qcReport?.previewStyleStale)).length;
      if (previewWarning) {
        wb.notify?.({ type: 'warning', title: previewWarning });
      } else if (staleCount > 0) {
        wb.notify?.({ type: 'success', title: `项目设置已生效，其余 ${staleCount} 段已标待刷新（点「整片预览」自动统一重绘）` });
      } else {
        wb.notify?.({ type: 'success', title: '项目设置已更新并同步' });
      }
    } catch (err) {
      if (isCancelledError(err)) {
        wb.notify?.({ type: 'info', title: '已停止后台预览刷新（新参数已保存，可随时重新预览）' });
        await ctx.loadProjectDetail(projectId, { preserveError: true, targetSceneId: activeSceneId.value || '' }).catch(() => {});
      } else {
        errorMsg.value = err.message;
      }
    } finally {
      endVideoProgress();
      busyAction.value = '';
      if (!succeeded && !errorMsg.value) {
        // already handled cleanly
      }
    }
  }

  async function runDeleteActiveProject() {
    if (!activeProject.value || busy.value) return;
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
      ctx.startNewProject();
      wb.notify?.({ type: 'success', title: '项目已删除' });
    } catch (err) {
      errorMsg.value = err.message;
    } finally {
      busyAction.value = '';
    }
  }

  async function runDeleteBgm(bgmId) {
    if (!bgmId || busy.value) return;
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

  const styleImport = useVideoStyleImport(ctx, { runSwitchProjectStyle });

  return {
    setBgmFileInput,
    onAudioModeChange,
    onBgmChange,
    triggerBgmUpload,
    onBgmFileSelected,
    runGenerateFirstSample,
    approveAndGenerateAll,
    runGenerateAllScenes,
    runBuildFullPreview,
    onExportMenuSelect,
    runSwitchProjectStyle,
    runUpdateProjectSettings,
    runApplyProjectSettings,
    runRenderProject,
    runDeleteActiveProject,
    runDeleteBgm,
    ...styleImport,
  };
}
