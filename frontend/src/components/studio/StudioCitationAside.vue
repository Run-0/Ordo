<template>
  <section id="editor-ai" class="ios-inset-panel" :aria-label="wb.l('引用依据摘录', 'Citations')">
    <div class="citation-aside-head">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;">
        <h3 class="citation-aside-title">
          {{ citations.length ? wb.l(`引用依据摘录 (${citations.length})`, `Citations (${citations.length})`) : wb.l('知识切片参考', 'Matched Knowledge') }}
        </h3>
        <EvidenceBadge
          v-if="draftEvidenceGrade"
          :wb="wb"
          :grade="draftEvidenceGrade"
          :groundedness="draftGroundedness"
          source-type="knowledge"
          show-source-type
        />
      </div>
      <n-button
        id="collapse-citations-btn"
        quaternary
        size="tiny"
        @click="$emit('collapse')"
      >
        {{ wb.l('收起', 'Hide') }}
      </n-button>
    </div>

    <div v-if="citations.length" class="citation-list">
      <div v-for="(c, idx) in citations" :key="idx" class="citation-card">
        <div class="citation-card-head">
          <n-tag size="tiny" round type="info" :bordered="false">{{ wb.l(`依据 ${c.ref}`, `Ref ${c.ref}`) }}</n-tag>
          <strong class="citation-card-title">{{ c.sourceTitle || wb.l('参考资料', 'Source') }}</strong>
        </div>
        <p class="citation-quote">“{{ c.quote }}”</p>
      </div>
    </div>

    <details v-if="retrievedChunks.length" class="citation-chunks-details" :open="!citations.length">
      <summary class="citation-chunks-summary">{{ wb.l(`命中的知识切片（${retrievedChunks.length} 个）`, `Matched chunks (${retrievedChunks.length})`) }}</summary>
      <div class="citation-list" style="margin-top:8px;">
        <div v-for="(chunk, idx) in retrievedChunks" :key="idx" class="citation-card">
          <div class="citation-card-head">
            <n-tag size="tiny" round :bordered="false">{{ chunk.evidenceId || `E${idx + 1}` }}</n-tag>
            <strong class="citation-card-title" style="font-size:12.5px;color:var(--text-secondary);">{{ chunk.sourceTitle }}</strong>
          </div>
          <p class="citation-quote">{{ chunk.text }}</p>
        </div>
      </div>
    </details>
  </section>
</template>

<script setup>
import { NButton, NTag } from 'naive-ui';
import EvidenceBadge from '../EvidenceBadge.vue';

defineProps({
  wb: { type: Object, required: true },
  citations: { type: Array, default: () => [] },
  retrievedChunks: { type: Array, default: () => [] },
  draftEvidenceGrade: { type: String, default: '' },
  draftGroundedness: { type: String, default: '' },
});

defineEmits(['collapse']);
</script>
