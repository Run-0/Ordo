<template>
  <section id="page-idea" class="page-shell" aria-labelledby="idea-title">
    <div class="ios-header-row">
      <n-tabs type="segment" :value="'idea'" style="max-width:180px;">
        <n-tab name="idea">{{ wb.l('评估新想法', 'Evaluate Idea') }}</n-tab>
      </n-tabs>
    </div>

    <div class="ios-card">
      <h1 id="idea-title" class="sr-only" tabindex="-1">{{ wb.l('评估新想法', 'Evaluate Idea') }}</h1>

      <div style="display:flex;flex-direction:column;gap:8px;">
        <label for="idea-input" style="font-size:14px;font-weight:600;">{{ wb.l('写下一句突发想法', 'Describe a New Idea') }}</label>
        <n-input
          v-model:value="ideaText"
          type="textarea"
          :rows="5"
          :placeholder="wb.l('输入一句想写的内容想法', 'Write a short content idea to evaluate')"
          :input-props="{ id: 'idea-input', maxlength: 300 }"
          :disabled="wb.busy.value"
        />
      </div>

      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <ModelSelector id="idea-model-selector" :wb="wb" size="medium" />
        <n-button id="diagnose-idea-btn" type="primary" :loading="wb.aiTask.active && wb.aiTask.page === 'idea'" :disabled="wb.busy.value || wb.aiTask.active" @click="diagnose">
          {{ (wb.aiTask.active && wb.aiTask.page === 'idea')
            ? wb.l(`正在评估 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Evaluating (${wb.formatElapsed(wb.aiTask.elapsedSec)})`)
            : wb.l('AI 诊断与评估', 'Evaluate with AI') }}
        </n-button>
      </div>

      <p v-if="ideaError" id="idea-error" class="form-error" role="alert">{{ ideaError }}</p>

      <AiThinkingCard
        v-if="wb.aiTask.active && wb.aiTask.page === 'idea'"
        :label="wb.aiTask.label"
        :steps="wb.aiTask.steps"
        :elapsed-sec="wb.aiTask.elapsedSec"
        :recovered="wb.aiTask.recovered"
        :model-label="wb.activeModelLabel.value"
        :cancelling="wb.aiTask.cancelling"
        compact
        @cancel="wb.cancelActiveAiTask()"
      />

      <div v-if="diagnosis" id="idea-diagnosis-result" class="ios-inset-panel">
        <div class="ios-header-row">
          <strong style="font-size:15px;">{{ wb.l('诊断建议', 'Evaluation') }}</strong>
          <n-tag id="idea-fit-badge" :type="fitBadge.type" size="small" round>{{ fitBadge.label }}</n-tag>
        </div>
        <p id="idea-fit-reason" style="font-size:14px;color:var(--text-primary);line-height:1.65;">{{ diagnosis.fitReason }}</p>
        <p id="idea-evidence-eval" style="font-size:13.5px;color:var(--text-secondary);">{{ diagnosis.evidenceEvaluation }}</p>

        <div class="ios-row-col" style="background:var(--bg-surface);">
          <strong id="idea-rec-title" style="font-size:15px;">{{ diagnosis.recommendedTitle }}</strong>
          <p id="idea-rec-angle" style="font-size:13.5px;color:var(--text-secondary);">{{ diagnosis.recommendedAngle }}</p>
        </div>

        <div>
          <n-button id="adopt-diagnosed-idea-btn" type="primary" size="small" :disabled="wb.busy.value" @click="adoptIdea">
            {{ wb.l('采纳加入待写选题', 'Add to Topic Queue') }}
          </n-button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { NTabs, NTab, NInput, NButton, NTag } from 'naive-ui';
import ModelSelector from '../components/ModelSelector.vue';
import { addPlannedItems } from '../composables/usePlanningAndPlaybook.js';
import AiThinkingCard from '../components/AiThinkingCard.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const ideaText = ref('');
const ideaError = ref('');
const diagnosis = ref(null);

const fitBadge = computed(() => {
  const map = {
    recommended: { label: props.wb.l('契合推荐', 'Good Fit'), type: 'success' },
    needs_materials: { label: props.wb.l('缺少资料', 'Needs Sources'), type: 'warning' },
    off_topic: { label: props.wb.l('偏离定位', 'Off Topic'), type: 'error' },
  };
  return map[diagnosis.value?.fit] || map.recommended;
});

function diagnose() {
  const text = ideaText.value.trim();
  if (text.length < 3) {
    props.wb.showToast('请输入至少 3 个字的想法', true);
    return;
  }
  props.wb.runAiTask({
    page: 'idea',
    label: '评估新想法',
    steps: ['对照账号定位与现有知识库匹配度', '评估读者痛点与支撑依据是否足够', '给出可直接落地的标题与切入角度'],
    errorRef: ideaError,
    task: async () => {
      diagnosis.value = await props.wb.request('/api/plan/evaluate-idea', { method: 'POST', body: { idea: text } });
    },
  });
}

function adoptIdea() {
  if (!diagnosis.value) return;
  const existing = new Set((props.wb.state.value?.items || []).map(i => i.id));
  props.wb.runAction(ideaError, async () => {
    await addPlannedItems(props.wb, [{
      title: diagnosis.value.recommendedTitle,
      angle: diagnosis.value.recommendedAngle,
      reason: diagnosis.value.fitReason,
      sourceIds: diagnosis.value.matchedSourceIds,
    }], { editorRefresh: true });
    diagnosis.value = null;
    ideaText.value = '';
    const created = (props.wb.state.value?.items || []).filter(i => !existing.has(i.id));
    if (created.length) {
      props.wb.selectedId.value = created[0].id;
      props.wb.syncEditorFromCurrent(true);
    }
    props.wb.showToast('已加入待写选题');
    props.wb.navigate('planning');
  });
}
</script>
