import { ref, computed, watch } from 'vue';
import { addPlannedItems, createPlaybookRule, updatePlaybookRule } from './usePlanningAndPlaybook.js';

export function useDiagnoseActions(wb) {
  const questionInput = ref('');
  const diagnoseLoading = computed(() => wb.aiTask.active && wb.aiTask.page === 'diagnose');
  const diagnoseError = ref('');
  const selectedDiagId = ref('');
  const transientDiag = ref(null);
  const adoptedTopicTitles = ref([]);

  const rep = computed(() => wb.report.value);
  const savedDiagnoses = computed(() => (Array.isArray(wb.state.value?.diagnoses) ? wb.state.value.diagnoses : []));
  const playbook = computed(() => (Array.isArray(wb.state.value?.playbook) ? wb.state.value.playbook : []));
  const enabledPlaybookCount = computed(() => playbook.value.filter(p => p.enabled).length);

  const activeDiag = computed(() => {
    if (selectedDiagId.value) {
      const found = savedDiagnoses.value.find(d => d.id === selectedDiagId.value);
      if (found) return found;
    }
    return savedDiagnoses.value[0] || transientDiag.value || null;
  });

  watch(savedDiagnoses, list => {
    if (list.length && !list.some(d => d.id === selectedDiagId.value)) {
      selectedDiagId.value = list[0].id;
    } else if (!list.length) {
      selectedDiagId.value = '';
    }
  }, { immediate: true });

  const aiReady = computed(() => Boolean(wb.connectionView.value?.canGenerateDraft));
  const aiDisabledHint = computed(() => wb.connectionView.value?.reason || '需先在设置中配置可用 AI 模型才可运行诊断。');

  function previewQuestion(text) {
    const clean = String(text || '').trim();
    return clean.length > 14 ? `${clean.slice(0, 14)}…` : clean;
  }

  function selectDiagnosis(id) {
    selectedDiagId.value = id;
    transientDiag.value = null;
  }

  function isRuleAdopted(ruleText) {
    const clean = String(ruleText || '').trim();
    return playbook.value.some(p => p.rule === clean);
  }

  function isRuleEnabled(ruleId) {
    return Boolean(playbook.value.find(p => p.id === ruleId && p.enabled));
  }

  function isTopicAdopted(title) {
    const clean = String(title || '').trim();
    if (adoptedTopicTitles.value.includes(clean)) return true;
    return (wb.state.value?.items || []).some(item => !item.archived && item.status !== 'published' && item.title === clean);
  }

  function isTopicDuplicate(topic) {
    const clean = String(topic?.title || '').trim();
    if (!clean) return false;
    if (adoptedTopicTitles.value.includes(clean)) return false;
    if (topic?.duplicateRisk) return true;
    const norm = clean.toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, '');
    if (!norm) return false;
    return (wb.state.value?.items || []).some(item => {
      if (item.archived && item.status !== 'published') return false;
      const t1 = String(item.title || '').toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, '');
      const t2 = String(item.publishedTitle || '').toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, '');
      return (t1 && t1 === norm) || (t2 && t2 === norm);
    });
  }

  function duplicateConflictText(topic) {
    const hit = Array.isArray(topic?.similarItems) ? topic.similarItems[0] : null;
    if (hit?.title) {
      const statusLabel = hit.status === 'published' ? '已发布' : '已有选题';
      const pct = hit.similarity ? `（重合度 ${hit.similarity}%）` : '';
      return wb.l(`与${statusLabel}「${hit.title}」重合${pct}`, `Overlaps with "${hit.title}"`);
    }
    return wb.l('与已发布或已有选题重名，无法重复起草', 'Duplicates an existing or published topic');
  }

  function goAddSourceForTopic(topic) {
    if (wb.busy.value) return;
    wb.sourcePrefillTitle.value = String(topic?.title || '').trim().slice(0, 200);
    wb.sourceTab.value = 'text';
    wb.navigate('sources', { focus: false });
  }

  function fixToRuleText(fix) {
    const area = String(fix?.area || '').trim();
    const suggestion = String(fix?.suggestion || '').trim();
    const combined = area ? `${area}：${suggestion}` : suggestion;
    return combined.slice(0, 118);
  }

  function applyFixToDraft(fix) {
    const area = String(fix?.area || '').trim();
    const suggestion = String(fix?.suggestion || '').trim();
    const instruction = area ? `按「${area}」优化：${suggestion}` : suggestion;
    void wb.openStudioWithRefine(instruction);
  }

  function saveFixAsRule(fix) {
    const rule = fixToRuleText(fix);
    if (!rule || wb.busy.value || isRuleAdopted(rule)) return;
    wb.runAction(diagnoseError, async () => {
      await createPlaybookRule(wb, {
        rule,
        evidence: String(fix?.beforeOrIssue || '').trim().slice(0, 180),
      });
      wb.showToast('已记住这条改法，下次写作会自动参考');
    });
  }

  function runAiDiagnosis() {
    if (wb.aiTask.active || wb.busy.value) return;
    wb.runAiTask({
      page: 'diagnose',
      label: 'AI 诊断',
      steps: ['梳理发布时间线与各篇互动数据', '对照高赞与掉队笔记正文开头', '生成大白话改法建议与测试选题'],
      errorRef: diagnoseError,
      task: async () => {
        const res = await wb.request('/api/report/ai-diagnose', {
          method: 'POST',
          body: { question: questionInput.value },
        });
        if (res?.state) {
          wb.applyServerState(res.state);
          selectedDiagId.value = res.savedRecord?.id || res.state.diagnoses?.[0]?.id || '';
          transientDiag.value = null;
        } else {
          transientDiag.value = res;
          selectedDiagId.value = '';
        }
        adoptedTopicTitles.value = [];
        wb.showToast('AI 诊断完成，结果已保存');
      },
    });
  }

  function adoptSuggestedRule(item) {
    if (wb.busy.value || isRuleAdopted(item.rule)) return;
    wb.runAction(diagnoseError, async () => {
      await createPlaybookRule(wb, {
        rule: item.rule,
        evidence: item.evidence || '',
      });
      wb.showToast(`已记住经验卡：「${item.rule}」`);
    });
  }

  function disablePlaybookRule(ruleId) {
    if (wb.busy.value || !isRuleEnabled(ruleId)) return;
    wb.runAction(diagnoseError, async () => {
      await updatePlaybookRule(wb, ruleId, { enabled: false });
      wb.showToast('已停用该条旧经验卡');
    });
  }

  function adoptDiagnosedTopic(topic) {
    if (wb.busy.value || isTopicAdopted(topic.title) || isTopicDuplicate(topic)) return;
    wb.runAction(diagnoseError, async () => {
      await addPlannedItems(wb, [{
        title: topic.title,
        angle: topic.angle,
        reason: topic.reason,
        sourceIds: topic.sourceIds || [],
      }]);
      adoptedTopicTitles.value = [...adoptedTopicTitles.value, topic.title];
      wb.showToast(`已将「${topic.title}」加入待写选题`);
    });
  }

  async function deleteDiagnosisRecord(id) {
    if (wb.busy.value || !id) return;
    const ok = await wb.confirmAction({
      title: wb.l('删除诊断记录', 'Delete Diagnosis'),
      content: wb.l('删除后无法恢复该条历史复盘诊断，确认删除吗？', 'This diagnosis record will be permanently deleted. Continue?'),
      positiveText: wb.l('确认删除', 'Delete'),
      negativeText: wb.l('取消', 'Cancel'),
      type: 'error',
    });
    if (!ok) return;
    wb.runAction(diagnoseError, async () => {
      await wb.writeState(`/api/report/diagnoses/${encodeURIComponent(id)}`, 'DELETE', {});
      wb.showToast(wb.l('已删除该条诊断记录', 'Diagnosis record deleted'));
    });
  }

  return {
    questionInput,
    diagnoseLoading,
    diagnoseError,
    rep,
    savedDiagnoses,
    enabledPlaybookCount,
    activeDiag,
    aiReady,
    aiDisabledHint,
    previewQuestion,
    selectDiagnosis,
    isRuleAdopted,
    isRuleEnabled,
    isTopicAdopted,
    isTopicDuplicate,
    duplicateConflictText,
    goAddSourceForTopic,
    fixToRuleText,
    applyFixToDraft,
    saveFixAsRule,
    runAiDiagnosis,
    adoptSuggestedRule,
    disablePlaybookRule,
    adoptDiagnosedTopic,
    deleteDiagnosisRecord,
  };
}
