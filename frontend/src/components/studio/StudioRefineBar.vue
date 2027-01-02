<template>
  <div class="studio-refine-stack">
    <div v-if="refineSummary" id="ai-refine-summary" class="refine-result-strip" role="status">
      <span class="refine-result-text">{{ refineSummary }}</span>
      <div class="refine-result-actions">
        <n-button
          v-if="lastRefineVersionId"
          id="undo-ai-refine-btn"
          quaternary
          size="tiny"
          type="primary"
          :disabled="wb.busy.value || isStreamingDraft"
          @click="$emit('undo-refine')"
        >
          {{ wb.l('撤回', 'Undo') }}
        </n-button>
        <button type="button" class="refine-strip-close" :aria-label="wb.l('关闭提示', 'Dismiss')" @click="$emit('dismiss-summary')">×</button>
      </div>
    </div>

    <div v-if="!isPublished && hasBody && refineOpen" id="ai-refine-panel" class="refine-command-bar">
      <span v-if="selectedRange" id="refine-selection-chip" class="refine-scope-chip" :title="selectedRange.text">
        <span>{{ wb.l(`已选 ${selectedRange.text.length} 字`, `${selectedRange.text.length} chars`) }}</span>
        <button
          type="button"
          class="refine-chip-clear"
          :aria-label="wb.l('取消选中改为微调全文', 'Switch to full draft')"
          @click="$emit('clear-selection')"
        >×</button>
      </span>
      <input
        id="ai-refine-instruction"
        ref="refineInputRef"
        :value="refineInstruction"
        type="text"
        class="refine-command-input"
        maxlength="300"
        :placeholder="selectedRange
          ? wb.l('只改选中段落，如：改得更口语 / 删掉铺垫 / 换个更有吸引力的说法', 'Edit selection, e.g. more conversational or concise')
          : wb.l('告诉 AI 怎么改（划选正文可只改局部），如：开头换痛点设问 / 精简到200字', 'Tell AI how to edit (highlight text to edit a passage)')"
        :disabled="wb.busy.value || wb.aiTask.active"
        @input="$emit('update:refineInstruction', $event.target.value)"
        @keydown.enter.prevent="$emit('run-refine')"
        @keydown.esc="$emit('close-refine')"
      />
      <n-button
        id="run-ai-refine-btn"
        type="primary"
        size="small"
        :loading="isAiRefining"
        :disabled="wb.busy.value || wb.aiTask.active || !aiCanClick || !refineInstruction.trim()"
        @click="$emit('run-refine')"
      >
        {{ selectedRange ? wb.l('改选中段', 'Edit Selection') : wb.l('微调', 'Refine') }}
      </n-button>
    </div>

    <div v-if="!isPublished && !aiCanClick && !(wb.aiTask.active && wb.aiTask.page === 'studio')" id="ai-draft-status-hint" class="ai-status-inline" role="status">
      <span class="muted-label">{{ aiUnavailableReason }}</span>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <n-button
          v-if="wb.connectionView.value?.lockInfo?.kind === 'stale' && wb.connectionView.value?.lockInfo?.canClear"
          id="studio-unlock-stale-btn"
          quaternary
          size="tiny"
          type="warning"
          :disabled="wb.busy.value"
          @click="$emit('clear-stale-lock')"
        >
          解除残留锁
        </n-button>
        <n-button
          id="studio-refresh-ai-status"
          quaternary
          size="tiny"
          :disabled="wb.busy.value || Boolean(wb.aiConnection.loading)"
          @click="wb.loadConnectionStatus()"
        >
          刷新状态
        </n-button>
        <n-button
          id="studio-open-ai-settings"
          quaternary
          size="tiny"
          :disabled="wb.busy.value"
          @click="wb.openSettings('ai')"
        >
          AI 设置
        </n-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { NButton } from 'naive-ui';

defineProps({
  wb: { type: Object, required: true },
  isPublished: { type: Boolean, default: false },
  hasBody: { type: Boolean, default: false },
  refineOpen: { type: Boolean, default: false },
  refineInstruction: { type: String, default: '' },
  refineSummary: { type: String, default: '' },
  lastRefineVersionId: { type: String, default: '' },
  selectedRange: { type: Object, default: null },
  isStreamingDraft: { type: Boolean, default: false },
  isAiRefining: { type: Boolean, default: false },
  aiCanClick: { type: Boolean, default: false },
  aiUnavailableReason: { type: String, default: '' },
});

defineEmits([
  'update:refineInstruction',
  'clear-selection',
  'close-refine',
  'run-refine',
  'undo-refine',
  'dismiss-summary',
  'clear-stale-lock',
]);

const refineInputRef = ref(null);
defineExpose({
  focusInput: () => refineInputRef.value?.focus?.(),
});
</script>

<style scoped>
.studio-refine-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ai-status-inline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  font-size: 12.5px;
}

.refine-result-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px 6px 12px;
  border-radius: 10px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.5;
}

.refine-result-text { min-width: 0; flex: 1; }
.refine-result-actions { display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; }

.refine-strip-close {
  border: none;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  font-size: 15px;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.refine-strip-close:hover { background: var(--bg-hover-subtle); color: var(--text-primary); }

.refine-command-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 6px 5px 12px;
  border-radius: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.refine-command-bar:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-ring); }

.refine-scope-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 6px 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
}

.refine-chip-clear { border: none; background: transparent; color: inherit; cursor: pointer; padding: 0 2px; font-size: 13px; line-height: 1; opacity: 0.8; }
.refine-chip-clear:hover { opacity: 1; }

.refine-command-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.5;
  padding: 4px 0;
}
.refine-command-input::placeholder { color: var(--text-faint); }
</style>
