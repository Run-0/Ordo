import { safeUrl } from './workbench/workbenchFormatters.js';

export function useStudioDraftActions({
  wb,
  item,
  isPublished,
  hasBody,
  editorError,
  updatingSources,
  isStreamingDraft,
  streamStatusText,
  weakEvidenceModal,
  versionsModalOpen,
  refineInstruction,
  refineSummary,
  lastRefineVersionId,
  selectedRange,
  scrollEditorToBottom,
}) {
  async function updateBoundSources(nextIds) {
    const cur = item.value;
    if (!cur || cur.status === 'published' || updatingSources.value) return;
    const cleanIds = Array.isArray(nextIds) ? nextIds.slice(0, 10) : [];
    updatingSources.value = true;
    editorError.value = '';
    try {
      await wb.writeState(
        `/api/items/${encodeURIComponent(cur.id)}/sources`,
        'PATCH',
        { sourceIds: cleanIds, expectedRevision: cur.revision },
        { editorRefresh: false },
      );
      wb.showToast(cleanIds.length
        ? wb.l(`已更新参考资料（${cleanIds.length} 份）`, `Updated ${cleanIds.length} bound source(s)`)
        : wb.l('已清空绑定资料', 'Cleared bound sources'));
    } catch (error) {
      const message = error instanceof Error ? error.message : '更新参考资料失败。';
      editorError.value = message;
      wb.showToast(message, true);
    } finally {
      updatingSources.value = false;
    }
  }

  function saveManualDraft() {
    wb.runAction(editorError, async () => {
      await wb.saveEditorIfDirty();
      wb.showToast('已保存');
    });
  }

  async function runAiDraft({ allowWeakEvidence = false, skipConfirm = false } = {}) {
    const cur = item.value;
    if (!cur || wb.busy.value || wb.aiTask.active || cur.status === 'published') return;
    editorError.value = '';
    try {
      const latest = await wb.loadConnectionStatus();
      if (!latest || !wb.connectionView.value?.canGenerateDraft) {
        throw new Error(`${wb.connectionView.value?.reason || 'AI 暂不可用'} 未发送请求。`);
      }
      if (!skipConfirm) {
        const hasBound = Array.isArray(cur.sourceIds) && cur.sourceIds.length > 0;
        const data = wb.connectionData.value;
        const modelDesc = data?.providerName && data?.model ? `（${data.providerName} · ${data.model}）` : '';
        const notes = [`将向模型${modelDesc}发送定位与${hasBound ? '已绑定资料' : '相关资料'}生成初稿（受单次请求长度与安全护栏保护）。`];
        if (wb.editorDirty.value) notes.push('当前有未保存修改，起草成功后将覆盖标题与正文。');
        else if (cur.body) notes.push('起草成功后将替换现有正文并清除检查记录。');
        const confirmed = await wb.confirmAction({
          title: '确认发起 AI 起草',
          content: notes.join(' '),
          positiveText: '开始起草',
          type: wb.editorDirty.value || cur.body ? 'warning' : 'primary',
        });
        if (!confirmed) return;
      }
      if (!wb.connectionView.value?.canGenerateDraft) throw new Error('状态已过期，请刷新后重试。');
      await wb.runAiTask({
        page: 'studio',
        subTask: 'draft',
        label: 'AI 资料起草',
        steps: ['检索匹配资料', '流式生成正文', '校验并保存草稿'],
        errorRef: editorError,
        task: async () => {
          const prevTitle = wb.editorTitle.value;
          const prevBody = wb.editorBody.value;
          isStreamingDraft.value = true;
          streamStatusText.value = '正在准备资料并开始起草…';
          try {
            const nextState = await wb.requestSse(`/api/items/${encodeURIComponent(cur.id)}/ai-draft`, {
              body: allowWeakEvidence ? { allowWeakEvidence: true } : {},
              onStatus: msg => { streamStatusText.value = msg; },
              onDelta: delta => {
                streamStatusText.value = '正在流式生成正文…';
                if (typeof delta?.title === 'string' && delta.title) wb.editorTitle.value = delta.title;
                if (typeof delta?.body === 'string') {
                  wb.editorBody.value = delta.body;
                  scrollEditorToBottom();
                }
              },
            });
            wb.applyServerState(nextState, { editorRefresh: true });
            refineSummary.value = '';
            wb.showToast(allowWeakEvidence ? '已按弱依据生成草稿，发布前请人工核实' : 'AI 草稿已生成并保存');
          } catch (err) {
            wb.editorTitle.value = prevTitle;
            wb.editorBody.value = prevBody;
            if (err?.code === 'weak_evidence' && err?.data?.details?.canProceedWithWeakEvidence) {
              weakEvidenceModal.value = {
                open: true,
                message: err.message,
                details: err.data.details,
              };
              return;
            }
            throw err;
          } finally {
            isStreamingDraft.value = false;
            streamStatusText.value = '';
          }
        },
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : '操作没有完成，输入已保留。';
      editorError.value = message;
      wb.showToast(message, true);
    }
  }

  async function runAiRefine() {
    const cur = item.value;
    if (!cur || wb.busy.value || wb.aiTask.active || cur.status === 'published' || !hasBody.value) return;
    const instruction = refineInstruction.value.trim();
    if (!instruction) {
      editorError.value = '请先输入一句修改要求。';
      return;
    }
    const activeSelection = selectedRange.value ? { ...selectedRange.value } : null;
    editorError.value = '';
    try {
      const latest = await wb.loadConnectionStatus();
      if (!latest || !wb.connectionView.value?.canGenerateDraft) {
        throw new Error(`${wb.connectionView.value?.reason || 'AI 暂不可用'} 未发送请求。`);
      }
      if (wb.editorDirty.value) {
        await wb.saveEditorIfDirty();
      }
      const latestCur = wb.currentItem.value;
      if (!latestCur || latestCur.status === 'published') {
        throw new Error('当前内容状态已变化，无法发起微调。');
      }
      await wb.runAiTask({
        page: 'studio',
        subTask: 'refine',
        label: activeSelection ? 'AI 局部改写' : 'AI 局部微调',
        steps: activeSelection
          ? ['锁定选中片段与上下文', '流式改写选中内容', '无损替换并保留旧版']
          : ['读取修改指令与正文', '流式改写正文', '校验并保留旧版'],
        errorRef: editorError,
        task: async () => {
          const prevTitle = wb.editorTitle.value;
          const prevBody = wb.editorBody.value;
          isStreamingDraft.value = true;
          streamStatusText.value = activeSelection ? '正在精准改写选中片段…' : '正在按指令改写正文…';
          try {
            const reqBody = {
              instruction,
              expectedRevision: latestCur.revision,
              ...(activeSelection ? { selection: activeSelection } : {}),
            };
            const res = await wb.requestSse(`/api/items/${encodeURIComponent(latestCur.id)}/ai-refine`, {
              body: reqBody,
              onStatus: msg => { streamStatusText.value = msg; },
              onDelta: delta => {
                streamStatusText.value = activeSelection ? '正在流式替换选中片段…' : '正在流式改写正文…';
                if (typeof delta?.title === 'string' && delta.title) wb.editorTitle.value = delta.title;
                if (typeof delta?.body === 'string') {
                  wb.editorBody.value = delta.body;
                  if (!activeSelection) scrollEditorToBottom();
                }
              },
            });
            wb.applyServerState(res.state, { editorRefresh: true });
            const updatedCur = wb.currentItem.value;
            refineSummary.value = typeof res?.changeSummary === 'string' ? res.changeSummary : '已按指令完成微调。';
            lastRefineVersionId.value = res?.undoVersionId || updatedCur?.versions?.[0]?.id || '';
            refineInstruction.value = '';
            selectedRange.value = null;
            wb.showToast(activeSelection ? '已完成选中片段改写' : '已完成 AI 微调');
          } catch (err) {
            wb.editorTitle.value = prevTitle;
            wb.editorBody.value = prevBody;
            throw err;
          } finally {
            isStreamingDraft.value = false;
            streamStatusText.value = '';
          }
        },
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : '微调没有完成，原稿已保留。';
      editorError.value = message;
      wb.showToast(message, true);
    }
  }

  async function undoLastRefine() {
    const cur = item.value;
    const verId = lastRefineVersionId.value;
    if (!cur || !verId || wb.busy.value || wb.aiTask.active || cur.status === 'published') return;
    await wb.runAction(editorError, async () => {
      await wb.writeState(
        `/api/items/${encodeURIComponent(cur.id)}/restore-version`,
        'POST',
        { versionId: verId, expectedRevision: cur.revision },
        { editorRefresh: true },
      );
      refineSummary.value = '';
      lastRefineVersionId.value = '';
      selectedRange.value = null;
      wb.showToast('已撤回本次微调');
    });
  }

  async function restoreVersion(version) {
    const cur = item.value;
    if (!cur || wb.busy.value || wb.aiTask.active || cur.status === 'published') return;
    const dirtyNote = wb.editorDirty.value ? '当前页面还有未保存的编辑内容，恢复后会直接覆盖；' : '';
    const ok = await wb.confirmAction({
      title: `恢复至第 ${version.revision} 版？`,
      content: `${dirtyNote}系统会先把当前已保存正文保留为一条新快照，再恢复所选历史版本，并清除旧的发布前检查结果。`,
      positiveText: '确认恢复',
      type: 'warning',
    });
    if (!ok) return;
    await wb.runAction(editorError, async () => {
      await wb.writeState(
        `/api/items/${encodeURIComponent(cur.id)}/restore-version`,
        'POST',
        { versionId: version.id, expectedRevision: cur.revision },
        { editorRefresh: true },
      );
      versionsModalOpen.value = false;
      refineSummary.value = '';
      wb.showToast(`已恢复至第 ${version.revision} 版，请重新运行发布前检查`);
    });
  }

  async function copyBody() {
    const text = wb.editorBody.value;
    if (!text.trim()) return wb.showToast('正文为空', true);
    try {
      await navigator.clipboard.writeText(text);
      wb.showToast('正文已复制');
    } catch {
      wb.showToast('复制失败，请手动选中复制。', true);
    }
  }

  function downloadDraft(saved) {
    const sources = wb.state.value?.sources || [];
    const refs = (saved.sourceIds || []).map(id => sources.find(s => s.id === id)).filter(Boolean);
    const sourceText = refs.length
      ? '\n\n参考资料：\n' + refs.map((s, i) => `${i + 1}. ${s.title}${safeUrl(s.url) ? '\n' + safeUrl(s.url) : ''}`).join('\n')
      : '';
    const blob = new Blob([`\uFEFF${saved.title}\n\n${saved.body || ''}${sourceText}`], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${(saved.title || '内容草稿').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').slice(0, 80)}.txt`;
    document.body.append(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  function exportTxt() {
    const cur = item.value;
    if (!cur) return;
    wb.runAction(editorError, async () => {
      await wb.saveEditorIfDirty();
      const saved = wb.currentItem.value;
      if (!saved?.body?.trim()) throw new Error('正文为空，无法导出。');
      downloadDraft(saved);
    });
  }

  function archiveItem() {
    const cur = item.value;
    if (!cur || cur.status === 'published') return;
    wb.runAction(editorError, async () => {
      await wb.saveEditorIfDirty();
      await wb.writeState(`/api/items/${encodeURIComponent(cur.id)}/archive`, 'POST', {}, { editorRefresh: true });
      wb.selectedId.value = null;
      wb.syncEditorFromCurrent(true);
      wb.showToast('已移入归档');
    });
  }

  async function clearEditorBody() {
    if (!hasBody.value || isPublished.value || wb.busy.value) return;
    const ok = await wb.confirmAction({
      title: '清空当前正文',
      content: '仅清空编辑框中的正文文字以便重写，不会删除或归档当前选题；未点击「保存修改」前不会覆盖已保存版本。',
      positiveText: '清空文本框',
      type: 'warning',
    });
    if (!ok) return;
    wb.editorBody.value = '';
    editorError.value = '';
    wb.showToast('已清空文本框，可重新编写或使用 AI 资料起草');
  }

  async function exitCurrentStudio() {
    if (wb.busy.value || isPublished.value) return;
    if (!(await wb.confirmLeaveEditor())) return;
    wb.clearStudioView();
    wb.showToast('已退出当前编辑，创作空间已腾空');
  }

  async function exitApprovedKeepStatus(goPublish = false) {
    if (wb.busy.value) return;
    if (!(await wb.confirmLeaveEditor())) return;
    wb.clearStudioView();
    if (goPublish) {
      await wb.navigate('publish');
      return;
    }
    wb.showToast('已保留待发布状态并腾空创作空间');
  }

  return {
    updateBoundSources,
    saveManualDraft,
    runAiDraft,
    runAiRefine,
    undoLastRefine,
    restoreVersion,
    copyBody,
    exportTxt,
    archiveItem,
    clearEditorBody,
    exitCurrentStudio,
    exitApprovedKeepStatus,
  };
}
