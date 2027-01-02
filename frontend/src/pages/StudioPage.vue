<template>
  <section id="page-studio" class="page-shell page-shell--wide" aria-labelledby="studio-title">
    <div class="ios-header-row">
      <div class="ios-segmented" role="tablist">
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.studioTab.value === 'write' }"
          data-studio-tab="write"
          :disabled="wb.busy.value"
          @click="wb.studioTab.value = 'write'"
        >
          {{ wb.l('编辑正文', 'Write & Edit') }}
        </button>
        <button
          v-if="!isPublished"
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.studioTab.value === 'check' }"
          data-studio-tab="check"
          :disabled="wb.busy.value"
          @click="wb.studioTab.value = 'check'"
        >
          {{ wb.l('确认并送入待发布', 'Check & Approve') }}
        </button>
      </div>
      <div style="display:flex;align-items:center;gap:10px;">
        <n-button
          v-if="wb.studioTab.value === 'write' && hasCitationAside && asideCollapsed"
          id="expand-citations-btn"
          secondary
          size="small"
          @click="asideCollapsed = false"
        >
          {{ wb.l(`展开引用依据 (${citations.length || retrievedChunks.length})`, `Show Citations (${citations.length || retrievedChunks.length})`) }}
        </n-button>
        <span id="save-indicator" class="muted-label" role="status">{{ saveLabel }}</span>
      </div>
    </div>

    <div class="ios-card">
      <h1 id="studio-title" class="sr-only" tabindex="-1">{{ wb.l('创作空间', 'Writing Studio') }}</h1>

      <div v-show="!item" id="editor-empty" style="padding:36px 16px;text-align:center;">
        <n-empty :description="resumeItem ? wb.l('创作空间已腾空（另有未完成选题可随时继续）', 'Studio cleared (unfinished drafts available)') : wb.l('当前没有正在写作的草稿', 'No active draft selected')">
          <template #extra>
            <div style="display:flex;justify-content:center;gap:8px;flex-wrap:wrap;">
              <n-button v-if="resumeItem" id="resume-draft-btn" size="small" type="primary" secondary @click="wb.openItem(resumeItem.id)">
                {{ wb.l(`继续写「${shortTitle(resumeItem.title)}」`, `Resume "${shortTitle(resumeItem.title)}"`) }}
              </n-button>
              <n-button size="small" secondary @click="wb.navigate('planning')">{{ wb.l('去挑选选题', 'Pick a Topic') }}</n-button>
              <n-button v-if="approvedCount > 0" id="empty-go-publish-btn" size="small" quaternary @click="wb.navigate('publish')">
                {{ wb.l(`查看待发布队列 (${approvedCount})`, `Ready Queue (${approvedCount})`) }}
              </n-button>
            </div>
          </template>
        </n-empty>
      </div>

      <div v-show="Boolean(item)" id="editor-content" style="display:flex;flex-direction:column;gap:16px;">
        <div v-if="isPublished" id="studio-readonly-banner" class="ios-inset-panel" style="flex-direction:row;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
          <span>{{ item?.externalRecord ? '外部平台发布记录（由小红书数据表导入，仅作复盘归档）' : '正在查看已发布内容（只读历史记录）' }}</span>
          <n-button size="small" secondary @click="wb.navigate('report')">返回数据复盘</n-button>
        </div>

        <div v-if="isApproved" id="studio-approved-banner" class="ios-inset-panel" style="flex-direction:row;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;background:var(--ok-bg);border:1px solid var(--ok-border);">
          <span style="font-size:13px;color:var(--ok-text);">这篇内容已在「待发布」队列中；修改保存后会退回草稿重新检查。</span>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <n-button id="exit-approved-studio-btn" size="small" secondary :disabled="wb.busy.value" @click="exitApprovedKeepStatus(false)">
              保留待发布并腾空
            </n-button>
            <n-button id="back-to-publish-btn" size="small" type="primary" secondary :disabled="wb.busy.value" @click="exitApprovedKeepStatus(true)">
              回待发布页
            </n-button>
          </div>
        </div>

        <!-- 页签 1：编辑正文 -->
        <div v-show="wb.studioTab.value === 'write'" id="studio-tab-write" class="studio-write-grid" :class="{ 'has-aside': hasCitationAside && !asideCollapsed }">
          <form id="editor-form" class="editor-canvas" :class="{ 'is-streaming': isStreamingDraft }" @submit.prevent="saveManualDraft">
            <label class="sr-only" for="editor-title">内容标题</label>
            <textarea
              id="editor-title"
              ref="editorTitleRef"
              v-model="wb.editorTitle.value"
              name="title"
              class="editor-title-input"
              rows="1"
              required
              maxlength="200"
              :placeholder="wb.l('输入文章标题', 'Enter article title')"
              :readonly="isPublished || isStreamingDraft"
              :disabled="wb.busy.value"
              @keydown.enter.prevent="saveManualDraft"
              @input="syncEditorTitleHeight"
            />

            <div v-if="!isPublished" id="studio-bound-sources-bar" class="studio-bound-sources-bar">
              <span class="studio-bound-label">{{ wb.l('参考资料', 'Sources') }}</span>
              <n-select
                ref="boundSourcesSelectRef"
                id="studio-sources-select"
                class="studio-sources-select"
                size="small"
                multiple
                filterable
                clearable
                :max-tag-count="3"
                :value="boundSourceIds"
                :options="sourceSelectOptions"
                :placeholder="wb.l('选择或更换参考资料', 'Bind reference sources')"
                :disabled="wb.busy.value || isStreamingDraft || updatingSources"
                @update:value="updateBoundSources"
              />
              <EvidenceBadge
                v-if="draftEvidenceGrade"
                :wb="wb"
                :grade="draftEvidenceGrade"
                :groundedness="draftGroundedness"
                size="small"
              />
            </div>

            <label class="sr-only" for="editor-body">{{ wb.l('正文草稿', 'Draft body') }}</label>
            <textarea
              id="editor-body"
              ref="editorBodyRef"
              v-model="wb.editorBody.value"
              name="body"
              class="editor-body-textarea"
              rows="16"
              maxlength="20000"
              :placeholder="item?.externalRecord ? wb.l('该记录由外部数据表导入。', 'Imported from platform metrics file.') : wb.l('在此编写正文，或点击下方「AI 资料起草」…', 'Write your draft here, or click AI Draft below…')"
              :readonly="isPublished || isStreamingDraft"
              :disabled="wb.busy.value"
              @select="captureBodySelection"
              @mouseup="captureBodySelection"
              @keyup="captureBodySelection"
            ></textarea>

            <p v-if="editorError" id="editor-error" class="form-error" role="alert">{{ editorError }}</p>

            <div class="editor-bar">
              <div class="editor-bar-left">
                <template v-if="!isPublished">
                  <n-button id="save-draft" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value || isStreamingDraft || !wb.editorDirty.value">
                    {{ wb.l('保存修改', 'Save') }}
                  </n-button>
                  <ModelSelector id="studio-model-selector" :wb="wb" />
                  <n-button
                    v-if="!hasBody"
                    id="ai-draft"
                    secondary
                    size="small"
                    :loading="isAiDrafting"
                    :disabled="wb.busy.value || wb.aiTask.active || !aiCanClick"
                    @click="() => runAiDraft()"
                  >
                    {{ isAiDrafting ? wb.l(`起草中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Drafting (${wb.formatElapsed(wb.aiTask.elapsedSec)})`) : wb.l('AI 资料起草', 'AI Draft') }}
                  </n-button>
                  <n-button
                    v-else
                    id="toggle-ai-refine-btn"
                    secondary
                    size="small"
                    :type="refineOpen ? 'primary' : 'default'"
                    :loading="isAiRefining"
                    :disabled="wb.busy.value || (wb.aiTask.active && !isAiRefining)"
                    @click="toggleRefinePanel"
                  >
                    {{ isAiRefining ? wb.l(`微调中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Refining (${wb.formatElapsed(wb.aiTask.elapsedSec)})`) : wb.l('AI 局部微调', 'AI Refine') }}
                  </n-button>
                  <n-button id="copy-draft-btn" secondary size="small" :disabled="wb.busy.value || isStreamingDraft" @click="copyBody">
                    {{ wb.l('复制正文', 'Copy') }}
                  </n-button>
                </template>
                <template v-else>
                  <n-button id="copy-draft-btn" secondary size="small" :disabled="wb.busy.value" @click="copyBody">
                    {{ wb.l('复制正文', 'Copy') }}
                  </n-button>
                  <n-button id="export-draft" quaternary size="small" :disabled="wb.busy.value || !hasBody" @click="exportTxt">
                    {{ wb.l('导出 TXT', 'Export TXT') }}
                  </n-button>
                  <n-button v-if="itemVersions.length > 0" id="open-versions-btn" quaternary size="small" :disabled="wb.busy.value" @click="versionsModalOpen = true">
                    {{ wb.l(`历史版本 (${itemVersions.length})`, `History (${itemVersions.length})`) }}
                  </n-button>
                </template>
              </div>
              <div class="editor-bar-right">
                <span id="body-count" class="muted-label">{{ bodyLen }} {{ wb.l('字', 'chars') }}</span>
                <n-dropdown
                  v-if="!isPublished"
                  trigger="click"
                  placement="top-end"
                  :options="moreMenuOptions"
                  :disabled="wb.busy.value || isStreamingDraft"
                  @select="handleMoreMenuSelect"
                >
                  <n-button id="studio-more-btn" quaternary size="small" :disabled="wb.busy.value || isStreamingDraft">
                    {{ wb.l('更多 ⋯', 'More ⋯') }}
                  </n-button>
                </n-dropdown>
              </div>
            </div>

            <StudioRefineBar
              ref="refineBarRef"
              :wb="wb"
              :is-published="isPublished"
              :has-body="hasBody"
              :refine-open="refineOpen"
              :refine-instruction="refineInstruction"
              :refine-summary="refineSummary"
              :last-refine-version-id="lastRefineVersionId"
              :selected-range="selectedRange"
              :is-streaming-draft="isStreamingDraft"
              :is-ai-refining="isAiRefining"
              :ai-can-click="aiCanClick"
              :ai-unavailable-reason="aiUnavailableReason"
              @update:refine-instruction="refineInstruction = $event"
              @clear-selection="selectedRange = null"
              @close-refine="refineOpen = false"
              @run-refine="runAiRefine"
              @undo-refine="undoLastRefine"
              @dismiss-summary="dismissRefineSummary"
              @clear-stale-lock="wb.clearStaleLock(editorError)"
            />

            <AiThinkingCard
              v-if="wb.aiTask.active && wb.aiTask.page === 'studio' && wb.aiTask.subTask !== 'verify'"
              :label="wb.aiTask.label"
              :steps="wb.aiTask.steps"
              :status-text="streamStatusText"
              :elapsed-sec="wb.aiTask.elapsedSec"
              :cancelling="wb.aiTask.cancelling"
              compact
              @cancel="wb.cancelActiveAiTask()"
            />
          </form>

          <StudioCitationAside
            v-if="hasCitationAside && !asideCollapsed"
            :wb="wb"
            :citations="citations"
            :retrieved-chunks="retrievedChunks"
            :draft-evidence-grade="draftEvidenceGrade"
            :draft-groundedness="draftGroundedness"
            @collapse="asideCollapsed = true"
          />
        </div>

        <!-- 页签 2：确认并送入待发布 -->
        <StudioCheckTab
          v-show="wb.studioTab.value === 'check'"
          :wb="wb"
          :item="item"
          :is-published="isPublished"
          :valid-text="validText"
          :ai-can-click="aiCanClick"
        />
      </div>
    </div>

    <StudioModals
      :wb="wb"
      :versions-open="versionsModalOpen"
      :item-versions="itemVersions"
      :is-published="isPublished"
      :weak-modal="weakEvidenceModal"
      @update:versions-open="versionsModalOpen = $event"
      @restore-version="restoreVersion"
      @update:weak-modal-open="weakEvidenceModal.open = $event"
      @weak-go-sources="goSourcesFromWeakModal"
      @weak-rebind="focusBoundSourcesFromWeakModal"
      @weak-proceed="confirmWeakEvidenceDraft"
    />
  </section>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { NButton, NEmpty, NDropdown, NSelect } from 'naive-ui';
import ModelSelector from '../components/ModelSelector.vue';
import AiThinkingCard from '../components/AiThinkingCard.vue';
import EvidenceBadge from '../components/EvidenceBadge.vue';
import StudioCitationAside from '../components/studio/StudioCitationAside.vue';
import StudioCheckTab from '../components/studio/StudioCheckTab.vue';
import StudioModals from '../components/studio/StudioModals.vue';
import StudioRefineBar from '../components/studio/StudioRefineBar.vue';
import { useStudioDraftActions } from '../components/studio/useStudioDraftActions.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const editorTitleRef = ref(null);
const editorBodyRef = ref(null);
const refineBarRef = ref(null);
const boundSourcesSelectRef = ref(null);
const updatingSources = ref(false);
const weakEvidenceModal = ref({ open: false, message: '', details: null });
const editorError = ref('');
const versionsModalOpen = ref(false);
const refineOpen = ref(false);
const refineInstruction = ref('');
const refineSummary = ref('');
const lastRefineVersionId = ref('');
const selectedRange = ref(null);
const isStreamingDraft = ref(false);
const streamStatusText = ref('');
const asideCollapsed = ref(false);

function syncEditorTitleHeight() {
  if (/[\r\n]/.test(props.wb.editorTitle.value || '')) props.wb.editorTitle.value = props.wb.editorTitle.value.replace(/[\r\n]+/g, ' ');
  const el = editorTitleRef.value;
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${el.scrollHeight}px`;
}
watch(() => [props.wb.editorTitle.value, props.wb.page.value], () => { void nextTick(syncEditorTitleHeight); }, { immediate: true });

const item = computed(() => props.wb.currentItem.value);
const isPublished = computed(() => item.value?.status === 'published');
const isApproved = computed(() => item.value?.status === 'approved');
const itemVersions = computed(() => Array.isArray(item.value?.versions) ? item.value.versions : []);
const isAiDrafting = computed(() => props.wb.aiTask.active && props.wb.aiTask.page === 'studio' && props.wb.aiTask.subTask === 'draft');
const isAiRefining = computed(() => props.wb.aiTask.active && props.wb.aiTask.page === 'studio' && props.wb.aiTask.subTask === 'refine');
const approvedCount = computed(() => (props.wb.state.value?.items || []).filter(i => i.status === 'approved' && !i.archived).length);
const resumeItem = computed(() => {
  const active = (props.wb.state.value?.items || []).filter(i => !i.archived && !['published', 'approved'].includes(i.status));
  const last = active.find(i => i.id === props.wb.lastDismissedId.value);
  return last || active[0] || null;
});
const hasBody = computed(() => Boolean(props.wb.editorBody.value.trim()));
const validText = computed(() => hasBody.value && Boolean(props.wb.editorTitle.value.trim()));
const bodyLen = computed(() => [...(props.wb.editorBody.value || '')].length);
const aiReady = computed(() => Boolean(props.wb.connectionView.value?.canGenerateDraft));
const aiServerReady = computed(() => {
  const data = props.wb.connectionData.value;
  return Boolean(data?.configured === true && data?.availability?.canGenerateDraft === true);
});
const aiCanClick = computed(() => aiReady.value || aiServerReady.value);
const aiUnavailableReason = computed(() => props.wb.connectionView.value?.reason || 'AI 暂不可用，请检查配置或刷新状态。');

const saveLabel = computed(() => {
  if (!item.value) return '';
  if (isPublished.value) return '只读历史';
  return props.wb.editorDirty.value ? '有未保存修改' : '已保存';
});

const citations = computed(() => Array.isArray(item.value?.ai?.citations) ? item.value.ai.citations : []);
const retrievedChunks = computed(() => Array.isArray(item.value?.ai?.retrievedChunks) ? item.value.ai.retrievedChunks : []);
const hasCitationAside = computed(() => Boolean(item.value?.ai) && (citations.value.length > 0 || retrievedChunks.value.length > 0));
const draftGroundedness = computed(() => item.value?.ai?.groundedness || '');
const draftEvidenceGrade = computed(() => {
  if (item.value?.ai?.evidence?.grade) return item.value.ai.evidence.grade;
  if (item.value?.ai?.groundedness === 'weak') return 'weak';
  if (item.value?.ai?.groundedness === 'ungrounded') return 'none';
  if (item.value?.ai?.groundedness === 'grounded') return 'strong';
  return '';
});
const boundSourceIds = computed(() => Array.isArray(item.value?.sourceIds) ? item.value.sourceIds : []);
const sourceSelectOptions = computed(() => (
  (props.wb.state.value?.sources || []).map(s => ({
    label: s.kind === 'builtin' ? `${s.title}（内置）` : s.title,
    value: s.id,
  }))
));

const moreMenuOptions = computed(() => {
  const opts = [];
  if (itemVersions.value.length > 0) opts.push({ label: `历史版本 (${itemVersions.value.length})`, key: 'versions' });
  if (hasBody.value) {
    opts.push({ label: '重新 AI 资料起草', key: 'ai-draft', disabled: !aiCanClick.value || props.wb.aiTask.active });
  }
  opts.push({ label: '导出 TXT', key: 'export', disabled: !hasBody.value });
  opts.push({ type: 'divider', key: 'div-actions' });
  opts.push({ label: '清空正文', key: 'clear', disabled: !hasBody.value });
  opts.push({ label: '腾空退出', key: 'exit' });
  opts.push({ label: '移入归档', key: 'archive', props: { style: 'color:var(--err-text);' } });
  return opts;
});

function scrollEditorToBottom() {
  void nextTick(() => {
    const el = editorBodyRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  });
}

const {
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
} = useStudioDraftActions({
  wb: props.wb,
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
});

function handleMoreMenuSelect(key) {
  if (key === 'versions') versionsModalOpen.value = true;
  else if (key === 'ai-draft') void runAiDraft();
  else if (key === 'export') exportTxt();
  else if (key === 'clear') clearEditorBody();
  else if (key === 'exit') exitCurrentStudio();
  else if (key === 'archive') archiveItem();
}

function goSourcesFromWeakModal() {
  weakEvidenceModal.value.open = false;
  props.wb.sourcePrefillTitle.value = item.value?.title || '';
  props.wb.navigate('sources', { focus: false });
}

function focusBoundSourcesFromWeakModal() {
  weakEvidenceModal.value.open = false;
  nextTick(() => { boundSourcesSelectRef.value?.focus?.(); });
}

function confirmWeakEvidenceDraft() {
  weakEvidenceModal.value.open = false;
  void runAiDraft({ allowWeakEvidence: true, skipConfirm: true });
}

function captureBodySelection() {
  if (isPublished.value || isStreamingDraft.value) return;
  const el = editorBodyRef.value;
  if (!el) return;
  const start = el.selectionStart;
  const end = el.selectionEnd;
  if (typeof start === 'number' && typeof end === 'number' && end > start) {
    const text = el.value.slice(start, end);
    if (text.trim().length >= 2) {
      selectedRange.value = { start, end, text };
      return;
    }
  }
  selectedRange.value = null;
}

function toggleRefinePanel() {
  refineOpen.value = !refineOpen.value;
  if (refineOpen.value) nextTick(() => refineBarRef.value?.focusInput?.());
}

function dismissRefineSummary() {
  refineSummary.value = '';
  lastRefineVersionId.value = '';
}

function shortTitle(val) {
  const s = String(val || '').trim();
  return s.length > 16 ? `${s.slice(0, 16)}…` : s;
}

watch(() => item.value?.id, () => {
  versionsModalOpen.value = false;
  refineOpen.value = false;
  refineInstruction.value = '';
  refineSummary.value = '';
  lastRefineVersionId.value = '';
  selectedRange.value = null;
  weakEvidenceModal.value = { open: false, message: '', details: null };
});

watch([() => item.value?.id, () => item.value?.revision], () => {
  editorError.value = '';
});

watch(() => props.wb.editorBody.value, () => {
  if (!isStreamingDraft.value && selectedRange.value) {
    const curText = props.wb.editorBody.value || '';
    const { start, end, text } = selectedRange.value;
    if (curText.slice(start, end) !== text) selectedRange.value = null;
  }
});

watch(
  [() => props.wb.pendingRefineInstruction.value, () => item.value?.id, () => hasBody.value],
  ([pending]) => {
    if (!pending || !item.value || isPublished.value || !hasBody.value) return;
    refineOpen.value = true;
    refineInstruction.value = pending;
    props.wb.pendingRefineInstruction.value = '';
    props.wb.showToast('已将诊断建议填入下方微调框，直接点「按指令微调」即可');
  },
  { immediate: true },
);
</script>

<style scoped>
.ios-segmented {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 4px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.ios-seg-btn {
  position: relative;
  border: none;
  background: transparent;
  padding: 7px 12px 9px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-faint);
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.ios-seg-btn:hover { background: var(--bg-hover-subtle); color: var(--text-secondary); }
.ios-seg-btn.active { color: var(--text-primary); font-weight: 600; }
.ios-seg-btn.active::before {
  content: "";
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 1px;
  height: 2.5px;
  border-radius: 999px;
  background: var(--accent);
  pointer-events: none;
}

.editor-bar-left { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; min-width: 0; }
.editor-bar-right { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.editor-canvas.is-streaming .editor-body-textarea { background: var(--accent-soft); }

.studio-bound-sources-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0 10px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}
.studio-bound-label { font-size: 12.5px; font-weight: 500; color: var(--text-secondary); flex-shrink: 0; }
.studio-sources-select { flex: 1; min-width: 200px; }
</style>
