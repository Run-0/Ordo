<template>
  <div>
    <n-modal
      :show="versionsOpen"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
      @update:show="val => $emit('update:versionsOpen', val)"
    >
      <div id="draft-versions-panel" class="versions-modal-card" role="dialog" aria-modal="true" aria-labelledby="versions-modal-title">
        <div class="versions-modal-header">
          <div>
            <h2 id="versions-modal-title" style="font-size:16px;font-weight:650;">草稿历史版本</h2>
            <p class="muted-label" style="font-size:12px;margin-top:2px;">每次手动保存、AI 起草或局部微调前自动保留最近 10 版，可随时回退。</p>
          </div>
          <n-button id="close-versions-modal" quaternary size="small" @click="$emit('update:versionsOpen', false)">关闭</n-button>
        </div>

        <div class="versions-modal-body">
          <p v-if="!itemVersions.length" class="muted-label">当前内容还没有历史版本快照。</p>
          <article v-for="(ver, idx) in itemVersions" :key="ver.id" class="version-card">
            <div class="version-card-head">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong style="font-size:13.5px;">第 {{ ver.revision }} 版</strong>
                <n-tag size="tiny" round :bordered="false" type="info">{{ versionSourceLabel(ver.source) }}</n-tag>
                <span class="muted-label" style="font-size:12px;">{{ formatDate(ver.savedAt) }}</span>
              </div>
              <n-button
                v-if="!isPublished"
                :id="`restore-version-${idx}`"
                size="tiny"
                secondary
                type="primary"
                :disabled="wb.busy.value || wb.aiTask.active"
                @click="$emit('restore-version', ver)"
              >
                恢复此版本
              </n-button>
            </div>
            <p v-if="ver.note" class="muted-label" style="font-size:12px;">{{ ver.note }}</p>
            <div class="version-title">{{ ver.title }}</div>
            <pre class="version-preview">{{ ver.body }}</pre>
          </article>
        </div>
      </div>
    </n-modal>

    <n-modal
      :show="weakModal.open"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
      @update:show="val => $emit('update:weakModalOpen', val)"
    >
      <div id="weak-evidence-modal" class="weak-modal-card" role="dialog" aria-modal="true" aria-labelledby="weak-evidence-modal-title">
        <div class="versions-modal-header">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <h2 id="weak-evidence-modal-title" style="font-size:16px;font-weight:650;">{{ wb.l('资料依据偏弱', 'Weak Evidence') }}</h2>
            <EvidenceBadge :wb="wb" grade="weak" source-type="knowledge" show-source-type />
          </div>
          <n-button quaternary size="small" @click="$emit('update:weakModalOpen', false)">{{ wb.l('关闭', 'Close') }}</n-button>
        </div>

        <p id="weak-evidence-reason" style="font-size:14px;line-height:1.65;color:var(--text-primary);margin:0;">
          {{ weakModal.details?.evidence?.reason || weakModal.message }}
        </p>

        <div v-if="weakModal.details?.missingTerms?.length" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <span class="muted-label" style="font-size:12.5px;">{{ wb.l('缺少关键词：', 'Missing:') }}</span>
          <n-tag v-for="term in weakModal.details.missingTerms" :key="term" size="tiny" round type="warning" :bordered="false">{{ term }}</n-tag>
        </div>

        <div v-if="weakModal.details?.evidence?.items?.length" class="weak-evidence-snippets">
          <div v-for="ev in weakModal.details.evidence.items.slice(0, 3)" :key="ev.id" class="citation-card">
            <div class="citation-card-head">
              <n-tag size="tiny" round :bordered="false">{{ ev.id }}</n-tag>
              <strong class="citation-card-title">{{ ev.sourceTitle }}</strong>
            </div>
            <p class="citation-quote">{{ ev.snippet }}</p>
          </div>
        </div>

        <div class="weak-modal-actions">
          <n-button id="weak-go-sources-btn" secondary size="small" @click="$emit('weak-go-sources')">
            {{ wb.l('去知识库补料', 'Add Sources') }}
          </n-button>
          <n-button id="weak-rebind-btn" secondary size="small" @click="$emit('weak-rebind')">
            {{ wb.l('换绑定资料', 'Change Sources') }}
          </n-button>
          <n-button id="weak-proceed-btn" type="warning" size="small" :disabled="wb.busy.value || wb.aiTask.active" @click="$emit('weak-proceed')">
            {{ wb.l('仍然生成（标弱依据）', 'Generate Anyway (Weak)') }}
          </n-button>
        </div>
      </div>
    </n-modal>
  </div>
</template>

<script setup>
import { NButton, NTag, NModal } from 'naive-ui';
import EvidenceBadge from '../EvidenceBadge.vue';
import { formatDate } from '../../composables/workbench/workbenchFormatters.js';

defineProps({
  wb: { type: Object, required: true },
  versionsOpen: { type: Boolean, default: false },
  itemVersions: { type: Array, default: () => [] },
  isPublished: { type: Boolean, default: false },
  weakModal: { type: Object, required: true },
});

defineEmits([
  'update:versionsOpen',
  'restore-version',
  'update:weakModalOpen',
  'weak-go-sources',
  'weak-rebind',
  'weak-proceed',
]);

function versionSourceLabel(source) {
  if (source === 'ai-draft') return 'AI 起草前';
  if (source === 'ai-refine') return 'AI 微调前';
  if (source === 'restore') return '版本恢复前';
  return '手动保存前';
}
</script>

<style scoped>
.versions-modal-card {
  width: min(720px, 92vw);
  max-height: 82vh;
  background: var(--bg-elevated);
  backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  box-shadow: var(--shadow-float);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.versions-modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--divider);
}

.versions-modal-body {
  padding: 16px 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.version-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.version-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.version-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.version-preview {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--bg-inset);
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 150px;
  overflow-y: auto;
}

.weak-modal-card {
  width: min(560px, 92vw);
  background: var(--bg-elevated, var(--bg-surface));
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.18);
}

.weak-evidence-snippets {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 220px;
  overflow-y: auto;
}

.weak-modal-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 4px;
}
</style>
