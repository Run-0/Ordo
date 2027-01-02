<template>
  <div id="ai-diagnose-result" class="ios-card diag-card-guard" style="gap:20px;">
    <!-- 1. 一句话结论 + 简短答疑（长对比折叠不晃眼） -->
    <div class="diag-hero-box">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
        <span class="diag-eyebrow">{{ wb.l('核心结论', 'Key Takeaway') }}</span>
        <span class="muted-label" style="font-size:12px;">
          {{ wb.l(`基于 ${activeDiag.measuredCount} 篇已发布数据 · 仅供优化参考`, `Based on ${activeDiag.measuredCount} measured post(s) · for reference`) }}
        </span>
      </div>
      <strong id="diag-core-conclusion" class="diag-conclusion-text">
        {{ activeDiag.coreConclusion }}
      </strong>
      <p id="diag-direct-answer" class="diag-answer-text">
        {{ activeDiag.directAnswer }}
      </p>

      <details v-if="activeDiag.comparisons?.length" id="diag-comparisons-details" class="diag-compare-details">
        <summary>查看数据对比依据（{{ activeDiag.comparisons.length }} 项）</summary>
        <div class="diag-compare-list">
          <div v-for="(cmp, idx) in activeDiag.comparisons" :key="idx" class="diag-compare-row">
            <strong>{{ cmp.label }}：</strong>
            <span>{{ cmp.detail }}</span>
          </div>
        </div>
      </details>
    </div>

    <!-- 2. 可直接落地的行动方案（合并改法与经验卡，每条都给明确去处） -->
    <div v-if="activeDiag.concreteFixes?.length || activeDiag.suggestedRules?.length || activeDiag.staleRuleHints?.length" style="display:flex;flex-direction:column;gap:12px;">
      <div class="ios-header-row">
        <div>
          <h3 class="diag-section-title">{{ wb.l('接下来怎么改', 'Actionable Improvements') }}</h3>
        </div>
        <n-button size="tiny" quaternary @click="wb.openSettings('profile')">{{ wb.l(`管理经验卡 (${enabledPlaybookCount}/10)`, `Playbook (${enabledPlaybookCount}/10)`) }}</n-button>
      </div>

      <n-alert v-for="hint in activeDiag.staleRuleHints || []" :key="hint.ruleId" type="warning" :show-icon="true">
        <template #header>旧规则可能需要调整：{{ hint.ruleText }}</template>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
          <span>{{ hint.advice }}</span>
          <n-button size="tiny" secondary :disabled="wb.busy.value || !actions.isRuleEnabled(hint.ruleId)" @click="actions.disablePlaybookRule(hint.ruleId)">
            {{ actions.isRuleEnabled(hint.ruleId) ? '停用旧规则' : '已停用' }}
          </n-button>
        </div>
      </n-alert>

      <div v-if="activeDiag.concreteFixes?.length" class="diag-action-list">
        <div v-for="(fix, idx) in activeDiag.concreteFixes" :key="`fix-${idx}`" class="diag-action-card">
          <div class="diag-action-head">
            <strong style="font-size:13.5px;color:var(--text-primary);">{{ fix.area }}</strong>
            <span v-if="fix.beforeOrIssue" class="diag-issue-hint">{{ fix.beforeOrIssue }}</span>
          </div>
          <p class="diag-action-body">{{ fix.suggestion }}</p>
          <div class="diag-action-bar">
            <n-button
              :id="`apply-fix-draft-${idx}`"
              size="tiny"
              type="primary"
              secondary
              :disabled="wb.busy.value"
              @click="actions.applyFixToDraft(fix)"
            >
              {{ wb.l('拿去改草稿', 'Apply to Draft') }}
            </n-button>
            <n-button
              :id="`save-fix-rule-${idx}`"
              size="tiny"
              secondary
              :disabled="wb.busy.value || actions.isRuleAdopted(actions.fixToRuleText(fix))"
              @click="actions.saveFixAsRule(fix)"
            >
              {{ actions.isRuleAdopted(actions.fixToRuleText(fix)) ? wb.l('已记住，下次按这写', 'Saved to Playbook') : wb.l('下次写作记住它', 'Save to Playbook') }}
            </n-button>
          </div>
        </div>
      </div>

      <div v-if="activeDiag.suggestedRules?.length" class="diag-rules-strip">
        <span class="muted-label" style="font-size:12px;">可加入经验卡的长期规则：</span>
        <div class="diag-rule-rows">
          <div v-for="(item, idx) in activeDiag.suggestedRules" :key="`rule-${idx}`" class="diag-rule-inline">
            <div style="flex:1;min-width:0;">
              <strong style="font-size:13px;color:var(--text-primary);">{{ item.rule }}</strong>
              <span v-if="item.evidence" class="muted-label" style="margin-left:8px;font-size:12px;">{{ item.evidence }}</span>
            </div>
            <n-button
              :id="`adopt-rule-${idx}`"
              size="tiny"
              type="primary"
              secondary
              style="flex-shrink:0;"
              :disabled="wb.busy.value || actions.isRuleAdopted(item.rule)"
              @click="actions.adoptSuggestedRule(item)"
            >
              {{ actions.isRuleAdopted(item.rule) ? '已采纳到经验卡' : '记住这条规则' }}
            </n-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 3. 下篇可直接写的选题建议 -->
    <div v-if="activeDiag.nextTopics?.length" style="display:flex;flex-direction:column;gap:10px;">
      <h3 class="diag-section-title">{{ wb.l('下篇可直接测试的新选题', 'Suggested Next Topics') }}</h3>
      <div class="topics-grid">
        <div
          v-for="(topic, idx) in activeDiag.nextTopics"
          :key="idx"
          class="diag-topic-card"
          :class="{ 'is-duplicate': actions.isTopicDuplicate(topic) }"
        >
          <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;">
            <strong style="font-size:14px;line-height:1.45;color:var(--text-primary);">{{ topic.title }}</strong>
            <n-tag
              v-if="actions.isTopicDuplicate(topic)"
              size="tiny"
              type="error"
              :bordered="false"
              style="flex-shrink:0;"
            >
              {{ wb.l('与旧作重合', 'Duplicate') }}
            </n-tag>
            <n-tag
              v-else-if="topic.needsMaterials"
              size="tiny"
              type="warning"
              :bordered="false"
              style="flex-shrink:0;"
            >
              {{ wb.l('需先补资料', 'Needs sources') }}
            </n-tag>
            <EvidenceBadge
              v-else
              :wb="wb"
              :grade="topic.evidenceGrade || 'strong'"
              :source-count="topic.sourceIds?.length || 0"
              style="flex-shrink:0;"
            />
          </div>
          <p class="diag-topic-desc">{{ topic.angle }}</p>
          <p v-if="actions.isTopicDuplicate(topic)" class="diag-topic-conflict">
            {{ actions.duplicateConflictText(topic) }}
          </p>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:auto;padding-top:6px;">
            <template v-if="actions.isTopicDuplicate(topic)">
              <n-button
                :id="`adopt-diag-topic-${idx}`"
                size="tiny"
                secondary
                disabled
              >
                {{ wb.l('已重合，跳过', 'Duplicate Skipped') }}
              </n-button>
              <n-button
                size="tiny"
                quaternary
                @click="actions.goAddSourceForTopic(topic)"
              >
                {{ wb.l('去知识库补新料', 'Add New Source') }}
              </n-button>
            </template>
            <template v-else-if="topic.needsMaterials && !actions.isTopicAdopted(topic.title)">
              <n-button
                :id="`gap-diag-topic-${idx}`"
                size="tiny"
                type="warning"
                secondary
                :disabled="wb.busy.value"
                @click="actions.goAddSourceForTopic(topic)"
              >
                {{ wb.l('去知识库补料', 'Add Source First') }}
              </n-button>
              <n-button
                :id="`adopt-diag-topic-${idx}`"
                size="tiny"
                quaternary
                :disabled="wb.busy.value"
                @click="actions.adoptDiagnosedTopic(topic, idx)"
              >
                {{ wb.l('先存为待写', 'Save to Queue') }}
              </n-button>
            </template>
            <template v-else>
              <n-button
                :id="`adopt-diag-topic-${idx}`"
                size="tiny"
                type="primary"
                secondary
                :disabled="wb.busy.value || actions.isTopicAdopted(topic.title)"
                @click="actions.adoptDiagnosedTopic(topic, idx)"
              >
                {{ actions.isTopicAdopted(topic.title) ? wb.l('已加入待写选题', 'Added to Queue') : wb.l('加入待写选题', 'Add to Queue') }}
              </n-button>
              <n-button
                v-if="actions.isTopicAdopted(topic.title)"
                size="tiny"
                quaternary
                @click="wb.navigate('planning')"
              >
                {{ wb.l('去待写选题', 'Open Queue') }}
              </n-button>
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { NButton, NTag, NAlert } from 'naive-ui';
import EvidenceBadge from '../EvidenceBadge.vue';

defineProps({
  wb: { type: Object, required: true },
  activeDiag: { type: Object, required: true },
  enabledPlaybookCount: { type: Number, required: true },
  actions: { type: Object, required: true },
});
</script>

<style scoped>
.diag-card-guard {
  min-width: 0;
  overflow-x: hidden;
}

.diag-hero-box {
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-left: 3px solid var(--accent);
  border-radius: 10px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.diag-eyebrow {
  font-size: 12px;
  font-weight: 600;
  color: var(--accent-text);
  letter-spacing: 0.02em;
}

.diag-conclusion-text {
  font-size: 15.5px;
  line-height: 1.55;
  color: var(--text-primary);
}

.diag-answer-text {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--text-secondary);
  white-space: pre-line;
}

.diag-compare-details {
  margin-top: 4px;
  padding-top: 8px;
  border-top: 1px solid var(--divider);
  font-size: 12.5px;
  color: var(--text-muted);
}

.diag-compare-details summary {
  cursor: pointer;
  user-select: none;
  color: var(--text-secondary);
  font-weight: 500;
}

.diag-compare-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
}

.diag-compare-row {
  font-size: 13px;
  line-height: 1.65;
  color: var(--text-secondary);
}

.diag-section-title {
  font-size: 14px;
  font-weight: 600;
  margin: 0;
  color: var(--text-primary);
}

.diag-action-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.diag-action-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.diag-action-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}

.diag-issue-hint {
  font-size: 12px;
  color: var(--text-muted);
}

.diag-action-body {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.68;
  color: var(--text-secondary);
  white-space: pre-line;
}

.diag-action-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 2px;
}

.diag-rules-strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
}

.diag-rule-rows { display: flex; flex-direction: column; gap: 8px; }
.diag-rule-inline { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.topics-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.diag-topic-card { background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: 12px; padding: 14px 16px; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.diag-topic-card.is-duplicate { border-color: rgba(220, 38, 38, 0.34); background: rgba(220, 38, 38, 0.04); }
.diag-topic-conflict { margin: 0; font-size: 12px; line-height: 1.5; color: #dc2626; }
.diag-topic-desc { margin: 0; font-size: 13px; line-height: 1.6; color: var(--text-secondary); }

@media (max-width: 560px) {
  .topics-grid {
    grid-template-columns: 1fr;
  }
}
</style>
