<template>
  <section id="page-diagnose" class="page-shell" aria-labelledby="diagnose-title">
    <div class="ios-header-row">
      <n-tabs type="segment" :value="'diagnose'" style="max-width:160px;">
        <n-tab name="diagnose">{{ wb.l('AI 诊断', 'AI Diagnose') }}</n-tab>
      </n-tabs>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        <n-button id="diag-open-playbook-btn" size="small" quaternary @click="wb.openSettings('profile')">
          {{ wb.l(`经验卡 (${enabledPlaybookCount}/10)`, `Playbook (${enabledPlaybookCount}/10)`) }}
        </n-button>
        <n-button id="diag-go-report-btn" size="small" secondary @click="wb.navigate('report')">
          {{ wb.l('查看数据复盘', 'View Analytics') }}
        </n-button>
      </div>
    </div>

    <div class="ios-card diag-card-guard">
      <h1 id="diagnose-title" class="sr-only" tabindex="-1">{{ wb.l('AI 诊断', 'AI Diagnose') }}</h1>

      <div class="ios-header-row" style="margin-bottom:10px;">
        <h2 style="font-size:15.5px;font-weight:600;margin:0;">{{ wb.l('AI 诊断', 'AI Diagnose') }}</h2>
        <ModelSelector id="diagnose-model-selector" :wb="wb" />
      </div>

      <div style="display:flex;flex-direction:column;gap:8px;">
        <label for="diagnose-question-input" style="font-size:13px;font-weight:500;">
          {{ wb.l('想让 AI 重点帮你看什么？（选填）', 'What should AI focus on? (optional)') }}
        </label>
        <textarea
          id="diagnose-question-input"
          v-model="questionInput"
          class="ios-textarea"
          rows="2"
          maxlength="1200"
          :placeholder="wb.l('输入想重点分析的问题（选填）', 'Ask a specific performance question (optional)')"
          :disabled="wb.busy.value || diagnoseLoading"
        ></textarea>

        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <n-button
            id="run-ai-diagnose-btn"
            type="primary"
            size="small"
            :loading="diagnoseLoading"
            :disabled="wb.busy.value || wb.aiTask.active || !rep?.measuredCount || !aiReady"
            @click="runAiDiagnosis"
          >
            {{ diagnoseLoading
              ? wb.l(`正在对比笔记分析（${wb.formatElapsed(wb.aiTask.elapsedSec)}）`, `Analyzing (${wb.formatElapsed(wb.aiTask.elapsedSec)})`)
              : wb.l('开始 AI 诊断', 'Run AI Diagnosis') }}
          </n-button>
          <span v-if="!rep?.measuredCount" class="muted-label" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span>需先在「数据复盘」导入至少 1 条已发布数据</span>
            <n-button text size="tiny" type="primary" @click="wb.navigate('report')">去导入数据</n-button>
          </span>
          <span v-else-if="diagnoseLoading" class="muted-label" style="font-size:12.5px;">
            后台分析中，切页不会中断。
          </span>
          <span v-else-if="wb.aiTask.active" class="muted-label" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span>另一个「{{ wb.aiTask.label }}」正在运行（{{ wb.formatElapsed(wb.aiTask.elapsedSec) }}）</span>
            <n-button v-if="wb.aiTask.page" text size="tiny" type="primary" @click="wb.returnToActiveAiTask()">查看进度</n-button>
          </span>
          <span v-else-if="!aiReady" id="ai-diagnose-status-hint" class="muted-label" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span>{{ aiDisabledHint }}</span>
            <n-button
              v-if="wb.connectionView.value?.lockInfo?.kind === 'stale' && wb.connectionView.value?.lockInfo?.canClear"
              id="diag-unlock-stale-btn"
              text
              size="tiny"
              type="warning"
              :disabled="wb.busy.value"
              @click="wb.clearStaleLock(diagnoseError)"
            >
              解除残留锁
            </n-button>
            <n-button id="diag-open-ai-settings" text size="tiny" type="primary" :disabled="wb.busy.value" @click="wb.openSettings('ai')">AI 设置</n-button>
          </span>
        </div>
      </div>

      <p v-if="diagnoseError" id="ai-diagnose-error" class="form-error" role="alert" style="margin-top:10px;">{{ diagnoseError }}</p>

      <!-- 最近保存的诊断历史切换栏（最多 5 条，刷新不丢失） -->
      <div v-if="savedDiagnoses.length" id="diag-history-bar" class="diag-history-bar">
        <span class="muted-label" style="font-size:12px;">最近诊断：</span>
        <div class="diag-history-chips">
          <button
            v-for="entry in savedDiagnoses"
            :key="entry.id"
            type="button"
            class="diag-history-chip"
            :class="{ active: activeDiag?.id === entry.id }"
            @click="selectDiagnosis(entry.id)"
          >
            {{ formatDate(entry.createdAt) }} · {{ entry.measuredCount }}篇
            <template v-if="entry.question"> · {{ previewQuestion(entry.question) }}</template>
          </button>
        </div>
        <n-button
          v-if="activeDiag?.id"
          id="delete-diag-history-btn"
          size="tiny"
          quaternary
          type="error"
          :disabled="wb.busy.value"
          @click="deleteDiagnosisRecord(activeDiag.id)"
        >
          删除当前记录
        </n-button>
      </div>
    </div>

    <AiThinkingCard
      v-if="diagnoseLoading"
      :label="wb.aiTask.label || 'AI 诊断'"
      :steps="wb.aiTask.steps"
      :elapsed-sec="wb.aiTask.elapsedSec"
      :recovered="wb.aiTask.recovered"
      :model-label="wb.activeModelLabel.value"
      :cancelling="wb.aiTask.cancelling"
      @cancel="wb.cancelActiveAiTask()"
    />

    <DiagnoseResultView
      v-if="activeDiag && !diagnoseLoading"
      :wb="wb"
      :active-diag="activeDiag"
      :enabled-playbook-count="enabledPlaybookCount"
      :actions="actions"
    />

    <div v-else-if="!diagnoseLoading" class="ios-card diag-card-guard" style="padding:28px 20px;text-align:center;">
      <p class="muted-label" style="margin:0;">
        {{ rep?.measuredCount
          ? wb.l('点击上方「开始 AI 诊断」，生成分析与优化建议。', 'Click "Run AI Diagnosis" above to analyze performance and get actionable fixes.')
          : wb.l('请先去「数据复盘」导入小红书导出表格。', 'Import platform metrics in Analytics first.') }}
      </p>
    </div>
  </section>
</template>

<script setup>
import { NTabs, NTab, NButton } from 'naive-ui';
import ModelSelector from '../components/ModelSelector.vue';
import AiThinkingCard from '../components/AiThinkingCard.vue';
import DiagnoseResultView from '../components/diagnose/DiagnoseResultView.vue';
import { formatDate } from '../composables/workbench/workbenchFormatters.js';
import { useDiagnoseActions } from '../composables/useDiagnoseActions.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const actions = useDiagnoseActions(props.wb);
const {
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
  runAiDiagnosis,
  deleteDiagnosisRecord,
} = actions;
</script>

<style scoped>
.diag-card-guard {
  min-width: 0;
  overflow-x: hidden;
}

.ios-textarea {
  width: 100%;
  box-sizing: border-box;
  border-radius: 9px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  padding: 8px 10px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--text-primary);
  resize: vertical;
  outline: none;
  font-family: inherit;
}

.ios-textarea:focus {
  border-color: var(--accent);
}

.diag-history-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--divider);
}

.diag-history-chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  flex: 1;
  min-width: 0;
}

.diag-history-chip {
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.diag-history-chip.active {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent-text);
  font-weight: 500;
}
</style>
