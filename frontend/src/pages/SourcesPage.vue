<template>
  <section id="page-sources" class="page-shell" aria-labelledby="sources-title">
    <div class="ios-header-row">
      <div class="ios-segmented" role="tablist">
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'all' }"
          data-source-tab="all"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'all'"
        >
          {{ wb.l('全部资料', 'All Sources') }}
        </button>
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'text' }"
          data-source-tab="text"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'text'"
        >
          {{ wb.l('新建文字资料', 'Add Document') }}
        </button>
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'subtitle' }"
          data-source-tab="subtitle"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'subtitle'"
        >
          {{ wb.l('导入视频字幕', 'Import Subtitles') }}
        </button>
      </div>
      <span id="source-total" class="muted-label">
        {{ wb.isEn.value ? `${allSources.length} sources` : `${allSources.length} 份资料` }}
      </span>
    </div>

    <div class="ios-card">
      <h1 id="sources-title" class="sr-only" tabindex="-1">{{ wb.l('知识库', 'Knowledge Base') }}</h1>

      <!-- 页签 1：全部资料 -->
      <div v-show="wb.sourceTab.value === 'all'" id="source-tab-all" style="display:flex;flex-direction:column;gap:14px;">
        <div id="source-filter-pills" style="display:flex;flex-wrap:wrap;gap:8px;">
          <button
            v-for="pill in sourceFilterDefs"
            :key="pill.value"
            type="button"
            class="filter-pill-btn"
            :class="{ active: sourceFilter === pill.value }"
            :data-source-filter="pill.value"
            @click="sourceFilter = pill.value"
          >
            {{ pill.label }}
          </button>
        </div>

        <p v-if="sourceListError" id="source-list-error" class="form-error" role="alert">{{ sourceListError }}</p>

        <div id="source-list" class="ios-list">
          <div v-if="!filteredSources.length" style="padding:36px 16px;text-align:center;">
            <n-empty :description="wb.l('当前分类暂无资料', 'No sources in this filter yet')">
              <template #extra>
                <n-button size="small" secondary @click="wb.sourceTab.value = 'text'">
                  {{ wb.l('新建文字资料', 'Add Document') }}
                </n-button>
              </template>
            </n-empty>
          </div>

          <article v-for="source in filteredSources" :key="source.id" class="ios-row-col source-card">
            <div class="ios-header-row">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;">
                <n-tag size="small" round :type="badgeOf(source).tagType" :class="badgeOf(source).extraClass" :bordered="false">
                  {{ badgeOf(source).label }}
                </n-tag>
                <strong class="ios-row-title">{{ source.title }}</strong>
              </div>
              <div style="display:inline-flex;align-items:center;gap:6px;flex-shrink:0;">
                <n-button
                  size="tiny"
                  secondary
                  type="primary"
                  :data-direct-draft-source="source.id"
                  :disabled="wb.busy.value || wb.aiTask.active"
                  @click="directDraftFromSource(source)"
                >
                  {{ wb.l('直接起草', 'Draft') }}
                </n-button>
                <button
                  v-if="source.kind !== 'builtin'"
                  type="button"
                  class="icon-btn"
                  :data-edit-source="source.id"
                  :aria-label="wb.l(`修改资料：${source.title}`, `Edit source: ${source.title}`)"
                  :title="wb.l('修改资料', 'Edit source')"
                  :disabled="wb.busy.value"
                  @click="openEditSource(source)"
                >
                  <AppIcon name="studio" />
                </button>
                <button
                  type="button"
                  class="icon-btn"
                  :aria-label="wb.l(`删除资料：${source.title}`, `Delete source: ${source.title}`)"
                  :title="usedCountOf(source.id) ? wb.l('已被内容引用，不能删除', 'Referenced by items, cannot delete') : wb.l('删除资料', 'Delete source')"
                  :disabled="wb.busy.value || usedCountOf(source.id) > 0"
                  @click="deleteSource(source)"
                >
                  <AppIcon name="trash" />
                </button>
              </div>
            </div>

            <p class="ios-row-desc">{{ previewContent(source.content) }}</p>

            <details v-if="String(source.content || '').length > 220" class="source-expand">
              <summary style="cursor:pointer;font-size:12.5px;color:var(--accent);">
                {{ wb.l('展开全文', 'Show full text') }}
              </summary>
              <p style="margin-top:8px;font-size:13.5px;color:var(--text-secondary);white-space:pre-wrap;line-height:1.7;">{{ source.content }}</p>
            </details>

            <div class="ios-row-meta">
              <span>
                {{ usedCountOf(source.id)
                  ? wb.l(`被引用 ${usedCountOf(source.id)} 次`, `Cited ${usedCountOf(source.id)}x`)
                  : wb.l('未被引用', 'Not cited') }}
              </span>
              <span>{{ formatDate(source.createdAt) }}</span>
            </div>
          </article>
        </div>
      </div>

      <!-- 页签 2：新建文字资料 -->
      <div v-show="wb.sourceTab.value === 'text'" id="source-tab-text" style="display:flex;flex-direction:column;gap:14px;">
        <div
          id="source-upload-box"
          class="dropzone"
          :class="{ 'drag-over': textDragOver }"
          @click="triggerDocPick"
          @dragover.prevent="textDragOver = true"
          @dragleave="textDragOver = false"
          @drop.prevent="onDocDrop"
        >
          <input ref="docFileInput" id="source-file-input" type="file" accept=".txt,.md,.markdown,.docx,.pdf" class="sr-only" @change="onDocPicked" />
          <strong>{{ wb.l('点击或拖入 .txt / .md / .docx / .pdf 文档', 'Click or drop a .txt / .md / .docx / .pdf file') }}</strong>
          <span>{{ wb.l('仅支持普通电子文字文档，本地免费解析；扫描件与含公式 PDF 会自动检测提醒', 'Parsed locally for free; scanned or math-formula PDFs are automatically flagged') }}</span>
        </div>

        <!-- PDF 导入配置条（拖入 .pdf 后展开，纯本地解析 + 扫描件/公式/乱码自动体检） -->
        <div v-if="pdfSession" id="pdf-import-panel" class="ios-inset-panel pdf-import-panel">
          <div class="ios-header-row" style="gap:8px;flex-wrap:wrap;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong style="font-size:13.5px;color:var(--text-primary);">{{ pdfSession.fileName }}</strong>
              <span class="muted-label" style="font-size:12px;">
                {{ wb.isEn.value ? `${pdfSession.totalPages} pages` : `共 ${pdfSession.totalPages} 页` }}
              </span>
              <n-tag size="tiny" round :bordered="false" :type="pdfStatusBadge.type">
                {{ pdfStatusBadge.label }}
              </n-tag>
            </div>
            <n-button id="cancel-pdf-import-btn" quaternary size="tiny" :disabled="pdfBusy" @click="clearPdfSession">
              {{ wb.l('取消', 'Cancel') }}
            </n-button>
          </div>

          <n-alert
            v-if="pdfSession.allScanned"
            id="pdf-health-alert"
            type="error"
            :bordered="false"
            role="alert"
          >
            {{ wb.l(
              '检测到该 PDF 为扫描件或纯图片（无有效电子文字层）。本工作台仅支持普通电子文字 PDF，暂无法识别扫描件；建议先用外部工具转为纯文本或 Markdown，或直接复制文字粘贴到下方正文框。',
              'This PDF appears to be scanned or image-only (no selectable text layer). Only standard text-layer PDFs are supported; convert to plain text / Markdown first or paste text below.'
            ) }}
          </n-alert>

          <n-alert
            v-else-if="pdfSession.hasFormulaOrGarbled"
            id="pdf-health-alert"
            type="warning"
            :bordered="false"
            role="status"
          >
            {{ wb.l(
              `检测到第 ${formatPageList(pdfSession.formulaPages)} 页可能包含特殊公式或疑似乱码（${pdfSession.warningReasons.join('、')}）。本工作台仅支持普通电子文字 PDF，直接提取可能导致公式丢失或错位；建议先转为纯文本 / Markdown 或手动复制后再导入。`,
              `Pages ${formatPageList(pdfSession.formulaPages)} appear to contain math formulas or garbled font encodings. Direct extraction may lose or misalign formulas; consider converting to plain text / Markdown first.`
            ) }}
          </n-alert>

          <n-alert
            v-else-if="pdfSession.scannedPages.length"
            id="pdf-health-alert"
            type="info"
            :bordered="false"
            role="status"
          >
            {{ wb.l(
              `第 ${formatPageList(pdfSession.scannedPages)} 页疑似扫描图片或空白页（无有效文字层），提取时将自动跳过，仅提取其余电子文字页。`,
              `Pages ${formatPageList(pdfSession.scannedPages)} have no text layer and will be skipped automatically during extraction.`
            ) }}
          </n-alert>

          <template v-if="!pdfSession.allScanned">
            <div class="pdf-controls-row">
              <div style="display:flex;align-items:center;gap:6px;">
                <label for="pdf-page-range" class="muted-label" style="font-size:12.5px;white-space:nowrap;">
                  {{ wb.l('页码范围', 'Page range') }}
                </label>
                <n-input
                  v-model:value="pdfPageRange"
                  size="small"
                  style="width:120px;"
                  :placeholder="wb.l('如 1-10', 'e.g. 1-10')"
                  :input-props="{ id: 'pdf-page-range' }"
                  :disabled="pdfBusy"
                />
              </div>

              <n-button
                id="run-pdf-import-btn"
                type="primary"
                size="small"
                :loading="pdfBusy"
                :disabled="pdfBusy || wb.busy.value || (pdfSession.hasFormulaOrGarbled && !pdfAllowRisky)"
                @click="runPdfExtraction"
              >
                {{ wb.l('免费提取文字', 'Extract Text Locally') }}
              </n-button>

              <span class="muted-label" style="font-size:12px;">
                {{ wb.l('纯本地免费解析，单次最多 50 页', 'Free local parsing, up to 50 pages per batch') }}
              </span>
            </div>

            <label v-if="pdfSession.hasFormulaOrGarbled" class="pdf-risk-check">
              <input
                id="pdf-allow-risky-extract"
                v-model="pdfAllowRisky"
                type="checkbox"
                :disabled="pdfBusy"
              />
              <span>{{ wb.l('我已知晓公式或特殊排版可能失真，仍仅提取可识别的普通文字', 'I understand formulas/layouts may distort; extract plain readable text anyway') }}</span>
            </label>
          </template>
        </div>

        <n-alert v-if="importWarning" id="source-import-warning" type="warning" :bordered="false" role="status">
          {{ importWarning }}
        </n-alert>

        <form id="source-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="submitTextSource">
          <div>
            <label for="source-text-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
              {{ wb.l('资料标题', 'Title') }}
            </label>
            <n-input
              v-model:value="textTitle"
              :placeholder="wb.l('输入资料标题', 'Enter source title')"
              :input-props="{ id: 'source-text-title', name: 'title', required: true, maxlength: 200 }"
              :disabled="wb.busy.value"
            />
          </div>

          <div>
            <div class="ios-header-row" style="margin-bottom:4px;">
              <label for="source-text-content" style="font-size:13px;font-weight:500;">
                {{ wb.l('资料正文', 'Content') }}
              </label>
              <span id="source-text-count" class="muted-label" :style="{ color: textContentLen > 20000 ? 'var(--err-text)' : '' }">
                {{ formatNumber(textContentLen) }} / 20,000 {{ wb.l('字', 'chars') }}
              </span>
            </div>
            <n-input
              v-model:value="textContent"
              type="textarea"
              :rows="9"
              :placeholder="wb.l('输入或粘贴资料正文', 'Type or paste source content')"
              :input-props="{ id: 'source-text-content', name: 'content', required: true }"
              :disabled="wb.busy.value"
            />
          </div>

          <p v-if="sourceError" id="source-error" class="form-error" role="alert">{{ sourceError }}</p>

          <div>
            <n-button id="save-source-btn" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value">
              {{ wb.l('保存到知识库', 'Save to Knowledge Base') }}
            </n-button>
          </div>
        </form>
      </div>

      <!-- 页签 3：导入视频字幕 -->
      <div v-show="wb.sourceTab.value === 'subtitle'" id="source-tab-subtitle" style="display:flex;flex-direction:column;gap:14px;">
        <div
          id="subtitle-upload-box"
          class="dropzone"
          :class="{ 'drag-over': subDragOver }"
          @click="triggerSubPick"
          @dragover.prevent="subDragOver = true"
          @dragleave="subDragOver = false"
          @drop.prevent="onSubDrop"
        >
          <input ref="subFileInput" id="subtitle-file-input" type="file" accept=".srt,.vtt,.txt" class="sr-only" @change="onSubPicked" />
          <div id="subtitle-drop-trigger">
            <strong>{{ wb.l('点击或拖入 .srt / .vtt / .txt 字幕文件', 'Click or drop a .srt / .vtt / .txt subtitle file') }}</strong>
            <span>{{ wb.l('自动去除时间码并拼成完整口播稿', 'Automatically strips timestamps into clean spoken transcript') }}</span>
          </div>
        </div>

        <form id="subtitle-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="submitSubtitleSource">
          <div>
            <label for="subtitle-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
              {{ wb.l('视频标题', 'Video Title') }}
            </label>
            <n-input
              v-model:value="subTitle"
              :placeholder="wb.l('输入视频标题', 'Enter video title')"
              :input-props="{ id: 'subtitle-title', name: 'title', required: true, maxlength: 200 }"
              :disabled="wb.busy.value"
            />
          </div>
          <div>
            <label for="subtitle-content" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
              {{ wb.l('口播正文', 'Transcript') }}
            </label>
            <n-input
              v-model:value="subContent"
              type="textarea"
              :rows="7"
              :placeholder="wb.l('粘贴口播台词或从上方导入字幕', 'Paste spoken transcript or drop a subtitle file above')"
              :input-props="{ id: 'subtitle-content', name: 'content', required: true, maxlength: 20000 }"
              :disabled="wb.busy.value"
            />
          </div>
          <p v-if="subtitleError" id="subtitle-error" class="form-error" role="alert">{{ subtitleError }}</p>
          <div>
            <n-button id="save-subtitle-btn" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value">
              {{ wb.l('保存字幕资料', 'Save Transcript') }}
            </n-button>
          </div>
        </form>
      </div>
    </div>

    <!-- 修改已有资料弹窗 -->
    <n-modal
      :show="Boolean(editingSource)"
      :mask-closable="!wb.busy.value"
      :close-on-esc="!wb.busy.value"
      transform-origin="center"
      @update:show="show => { if (!show) closeEditSource(); }"
    >
      <div
        id="edit-source-modal"
        class="edit-source-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="edit-source-heading"
      >
        <div class="ios-header-row">
          <h2 id="edit-source-heading" style="margin:0;font-size:16px;font-weight:650;color:var(--text-primary);">
            {{ wb.l('修改资料', 'Edit Source') }}
          </h2>
          <n-button quaternary size="tiny" :disabled="wb.busy.value" @click="closeEditSource">
            {{ wb.l('关闭', 'Close') }}
          </n-button>
        </div>

        <n-alert v-if="editingUsedCount > 0" type="info" :bordered="false">
          {{ wb.l(
            `该资料已被 ${editingUsedCount} 篇内容引用，修改后仅影响后续新起草，不改动已写好的原稿。`,
            `Referenced by ${editingUsedCount} item(s). Changes only affect future AI drafts and keep existing drafts untouched.`
          ) }}
        </n-alert>

        <form id="edit-source-form" style="display:flex;flex-direction:column;gap:12px;" @submit.prevent="submitEditSource">
          <div>
            <label for="edit-source-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
              {{ wb.l('资料标题', 'Title') }}
            </label>
            <n-input
              v-model:value="editTitle"
              :placeholder="wb.l('输入资料标题', 'Enter source title')"
              :input-props="{ id: 'edit-source-title', required: true, maxlength: 200 }"
              :disabled="wb.busy.value"
            />
          </div>

          <div>
            <div class="ios-header-row" style="margin-bottom:4px;">
              <label for="edit-source-content" style="font-size:13px;font-weight:500;">
                {{ wb.l('资料正文', 'Content') }}
              </label>
              <span class="muted-label" :style="{ color: editContentLen > 20000 ? 'var(--err-text)' : '' }">
                {{ formatNumber(editContentLen) }} / 20,000 {{ wb.l('字', 'chars') }}
              </span>
            </div>
            <n-input
              v-model:value="editContent"
              type="textarea"
              :rows="11"
              :placeholder="wb.l('输入资料正文', 'Enter source content')"
              :input-props="{ id: 'edit-source-content', required: true }"
              :disabled="wb.busy.value"
            />
          </div>

          <p v-if="editError" id="edit-source-error" class="form-error" role="alert">{{ editError }}</p>

          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <n-button id="cancel-edit-source-btn" size="small" quaternary :disabled="wb.busy.value" @click="closeEditSource">
              {{ wb.l('取消', 'Cancel') }}
            </n-button>
            <n-button id="save-edit-source-btn" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value || editContentLen > 20000">
              {{ wb.l('保存修改', 'Save Changes') }}
            </n-button>
          </div>
        </form>
      </div>
    </n-modal>

    <n-modal
      v-model:show="reuseModal.open"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
    >
      <div id="reuse-source-modal" class="edit-source-card" style="width:min(460px, 92vw);" role="dialog" aria-modal="true" aria-labelledby="reuse-source-title">
        <div class="ios-header-row">
          <h2 id="reuse-source-title" style="font-size:16px;font-weight:650;margin:0;">
            {{ wb.l('该资料已使用过', 'Source Already Used') }}
          </h2>
          <n-button quaternary size="small" @click="reuseModal.open = false">{{ wb.l('取消', 'Cancel') }}</n-button>
        </div>
        <p style="font-size:14px;line-height:1.65;margin:0;color:var(--text-primary);">
          {{ reuseModal.draftItem
            ? wb.l(`已有未发布草稿「${reuseModal.draftItem.title}」，可直接继续写，或基于该资料再起一篇新稿。`, `Unpublished draft "${reuseModal.draftItem.title}" already uses this source.`)
            : wb.l(`该资料已关联 ${reuseModal.usedCount} 篇已发布或归档内容，确认基于它再起一篇新稿吗？`, `This source is linked to ${reuseModal.usedCount} published/archived item(s). Create a new draft?`) }}
        </p>
        <div style="display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap;padding-top:4px;">
          <n-button
            v-if="reuseModal.draftItem"
            id="reuse-open-existing-btn"
            type="primary"
            size="small"
            :disabled="wb.busy.value"
            @click="openExistingDraftFromReuse"
          >
            {{ wb.l('继续写旧草稿', 'Open Existing Draft') }}
          </n-button>
          <n-button
            id="reuse-create-new-btn"
            :type="reuseModal.draftItem ? 'default' : 'primary'"
            :secondary="Boolean(reuseModal.draftItem)"
            size="small"
            :disabled="wb.busy.value"
            @click="createNewDraftFromReuse"
          >
            {{ wb.l('新建一篇', 'Create New Draft') }}
          </n-button>
        </div>
      </div>
    </n-modal>
  </section>
</template>

<script setup>
import { ref, computed, watch, onBeforeUnmount } from 'vue';
import { NTag, NButton, NEmpty, NInput, NAlert, NModal } from 'naive-ui';
import AppIcon from '../components/AppIcon.vue';
import { formatDate, formatNumber, sortNewest, arrayBufferToBase64 } from '../composables/useWorkbench.js';
import {
  parsePageRanges,
  inspectPdfFile,
  extractPdfTextPages,
} from '../utils/pdfImport.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const sourceFilterDefs = computed(() => [
  { value: 'all', label: props.wb.l('全部', 'All') },
  { value: 'unused', label: props.wb.l('未引用', 'Unused') },
  { value: 'text', label: props.wb.l('参考文本', 'Text Notes') },
  { value: 'video_transcript', label: props.wb.l('视频字幕', 'Transcripts') },
]);

const sourceFilter = ref('all');
const sourceListError = ref('');
const reuseModal = ref({ open: false, source: null, draftItem: null, usedCount: 0 });

const textDragOver = ref(false);
const textTitle = ref('');
const textContent = ref('');
const sourceError = ref('');
const docFileInput = ref(null);

const editingSource = ref(null);
const editTitle = ref('');
const editContent = ref('');
const editError = ref('');
const editContentLen = computed(() => [...(editContent.value || '')].length);
const editingUsedCount = computed(() => (editingSource.value ? usedCountOf(editingSource.value.id) : 0));

const pdfSession = ref(null);
let activePdfDoc = null;
let activePdfTask = null;
const pdfPageRange = ref('1-10');
const pdfAllowRisky = ref(false);
const pdfBusy = ref(false);

const pdfStatusBadge = computed(() => {
  const s = pdfSession.value;
  if (!s) return { type: 'default', label: '' };
  if (s.allScanned) return { type: 'error', label: props.wb.l('扫描件 / 无文字层（暂不支持）', 'Scanned / No Text Layer') };
  if (s.hasFormulaOrGarbled) return { type: 'warning', label: props.wb.l('检测到公式或疑似乱码', 'Formulas or Garbled Text Detected') };
  if (s.scannedPages.length) return { type: 'info', label: props.wb.l('含少量空白/扫描页', 'Contains Some Blank/Scanned Pages') };
  return { type: 'success', label: props.wb.l('文字层完整，可直接免费提取', 'Clean Text Layer · Ready') };
});

function formatPageList(pages) {
  if (!Array.isArray(pages) || !pages.length) return '';
  if (pages.length <= 6) return pages.join(props.wb.isEn.value ? ', ' : '、');
  return props.wb.isEn.value
    ? `${pages.slice(0, 6).join(', ')} (${pages.length} total)`
    : `${pages.slice(0, 6).join('、')} 等 ${pages.length}`;
}

const subDragOver = ref(false);
const subTitle = ref('');
const subContent = ref('');
const subtitleError = ref('');
const subFileInput = ref(null);

const allSources = computed(() => props.wb.state.value?.sources || []);
const filteredSources = computed(() => {
  return sortNewest(allSources.value).filter(s => {
    if (sourceFilter.value === 'all') return true;
    if (sourceFilter.value === 'unused') return usedCountOf(s.id) === 0;
    const isSub = s.sourceType === 'video_transcript';
    return sourceFilter.value === 'video_transcript' ? isSub : !isSub;
  });
});

const textContentLen = computed(() => [...(textContent.value || '')].length);
const importWarning = computed(() => {
  if (textContentLen.value <= 20000) return '';
  return props.wb.l(
    `当前正文共 ${formatNumber(textContentLen.value)} 字，超出单条资料 20,000 字上限。未作静默截断，请在下方正文框删减或分段后再保存。`,
    `Content has ${formatNumber(textContentLen.value)} chars, exceeding the 20,000-char limit. Trim or split below before saving.`,
  );
});

watch(() => props.wb.sourcePrefillTitle.value, val => {
  if (val && !textTitle.value.trim()) {
    textTitle.value = val;
    props.wb.sourcePrefillTitle.value = '';
  }
}, { immediate: true });

function usedCountOf(sourceId) {
  return (props.wb.state.value?.items || []).filter(item => (item.sourceIds || []).includes(sourceId)).length;
}

function badgeOf(source) {
  if (source.kind === 'builtin') return { label: props.wb.l('内置示例', 'Built-in'), tagType: 'default', extraClass: 'pill' };
  if (source.sourceType === 'video_transcript') return { label: props.wb.l('视频字幕', 'Transcript'), tagType: 'info', extraClass: 'pill-video' };
  return { label: props.wb.l('参考文本', 'Text'), tagType: 'default', extraClass: 'pill' };
}

function clearPdfSession() {
  pdfSession.value = null;
  pdfAllowRisky.value = false;
  const task = activePdfTask;
  const doc = activePdfDoc;
  activePdfTask = null;
  activePdfDoc = null;
  if (task && typeof task.destroy === 'function') {
    try { void task.destroy(); } catch { /* ignore */ }
  } else if (doc && typeof doc.destroy === 'function') {
    try { void doc.destroy(); } catch { /* ignore */ }
  }
}

onBeforeUnmount(() => {
  clearPdfSession();
});

function previewContent(val) {
  const s = String(val || '');
  return s.length > 220 ? `${s.slice(0, 220)}…` : s;
}

function openEditSource(source) {
  if (!source || source.kind === 'builtin' || props.wb.busy.value) return;
  editingSource.value = source;
  editTitle.value = source.title || '';
  editContent.value = source.content || '';
  editError.value = '';
}

function closeEditSource() {
  if (props.wb.busy.value) return;
  editingSource.value = null;
  editError.value = '';
}

function submitEditSource() {
  const target = editingSource.value;
  if (!target) return;
  const title = editTitle.value.trim();
  const content = editContent.value.trim();
  props.wb.runAction(editError, async () => {
    if (!title || !content) throw new Error(props.wb.l('请填写资料标题和正文。', 'Please provide both title and content.'));
    if ([...content].length > 20000) throw new Error(props.wb.l('资料正文超出 20,000 字上限，请先删减后再保存。', 'Content exceeds the 20,000-character limit.'));
    await props.wb.writeState(`/api/sources/${encodeURIComponent(target.id)}`, 'PATCH', { title, content });
    editingSource.value = null;
    editError.value = '';
    props.wb.showToast(props.wb.l('已保存资料修改。', 'Source updated.'));
  });
}

async function deleteSource(source) {
  if (props.wb.busy.value) return;
  const ok = await props.wb.confirmAction({
    title: props.wb.l('删除知识库资料', 'Delete Source'),
    content: props.wb.l(`确定删除「${source.title}」吗？删除后无法恢复。`, `Delete "${source.title}"? This cannot be undone.`),
    positiveText: props.wb.l('确认删除', 'Delete'),
    negativeText: props.wb.l('取消', 'Cancel'),
    type: 'error',
  });
  if (!ok) return;
  props.wb.runAction(sourceListError, async () => {
    await props.wb.writeState(`/api/sources/${encodeURIComponent(source.id)}`, 'DELETE', {});
    props.wb.showToast(props.wb.l('已删除资料。', 'Source deleted.'));
  });
}

function buildUniqueDraftTitle(baseTitle) {
  const clean = String(baseTitle || '新草稿').trim().slice(0, 110) || '新草稿';
  const existingTitles = new Set((props.wb.state.value?.items || []).map(i => i.title));
  if (!existingTitles.has(clean)) return clean;
  for (let n = 2; n < 1000; n += 1) {
    const candidate = `${clean} (${n})`;
    if (!existingTitles.has(candidate)) return candidate;
  }
  return `${clean} (${Date.now().toString().slice(-4)})`;
}

function createDraftForSource(source) {
  if (!source || props.wb.busy.value || props.wb.aiTask.active) return;
  const existingIds = new Set((props.wb.state.value?.items || []).map(i => i.id));
  const title = buildUniqueDraftTitle(source.title);
  props.wb.runAction(sourceListError, async () => {
    await props.wb.writeState('/api/plan', 'POST', {
      items: [{
        title,
        angle: '围绕本资料核心要点直接起草',
        reason: '从知识库直接起草',
        sourceIds: [source.id],
      }],
    }, { editorRefresh: false });
    const created = (props.wb.state.value?.items || []).find(i => !existingIds.has(i.id));
    if (created) {
      props.wb.studioDismissed.value = false;
      props.wb.selectedId.value = created.id;
      props.wb.studioTab.value = 'write';
      props.wb.syncEditorFromCurrent(true);
      await props.wb.navigate('studio', { focus: false });
      props.wb.showToast(props.wb.l('已绑定资料并进入创作空间', 'Source bound — ready to draft'));
    }
  });
}

function directDraftFromSource(source) {
  if (props.wb.busy.value || props.wb.aiTask.active) return;
  const items = props.wb.state.value?.items || [];
  const related = items.filter(i => (i.sourceIds || []).includes(source.id));
  const sameTitleActive = items.find(i => !i.archived && i.status !== 'published' && i.title === String(source.title || '').trim());
  const draftItem = related.find(i => !i.archived && i.status !== 'published') || sameTitleActive || null;
  if (related.length > 0 || draftItem) {
    reuseModal.value = {
      open: true,
      source,
      draftItem,
      usedCount: Math.max(related.length, draftItem ? 1 : 0),
    };
    return;
  }
  createDraftForSource(source);
}

async function openExistingDraftFromReuse() {
  const target = reuseModal.value.draftItem;
  reuseModal.value.open = false;
  if (!target) return;
  props.wb.studioDismissed.value = false;
  props.wb.selectedId.value = target.id;
  props.wb.studioTab.value = 'write';
  props.wb.syncEditorFromCurrent(true);
  await props.wb.navigate('studio', { focus: false });
}

function createNewDraftFromReuse() {
  const targetSource = reuseModal.value.source;
  reuseModal.value.open = false;
  if (targetSource) createDraftForSource(targetSource);
}

function triggerDocPick() {
  if (!props.wb.busy.value) docFileInput.value?.click();
}

function onDocPicked(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (file) handleDocumentImport(file);
}

function onDocDrop(e) {
  textDragOver.value = false;
  const file = e.dataTransfer?.files?.[0];
  if (file) handleDocumentImport(file);
}

async function handleDocumentImport(file) {
  if (!file || props.wb.busy.value || pdfBusy.value) return;
  sourceError.value = '';
  const ext = (file.name.split('.').pop() || '').toLowerCase();

  // 1) PDF：浏览器本地读取页数并自动体检扫描件/公式/乱码
  if (ext === 'pdf') {
    if (file.size > 30 * 1024 * 1024) {
      const msg = props.wb.l('PDF 文件超过 30 MB 上限，请拆分后再导入。', 'PDF exceeds the 30 MB limit.');
      sourceError.value = msg;
      props.wb.showToast(msg, true);
      return;
    }
    clearPdfSession();
    pdfBusy.value = true;
    try {
      const info = await inspectPdfFile(file);
      activePdfDoc = info.doc;
      activePdfTask = info.loadingTask;
      pdfAllowRisky.value = false;
      pdfSession.value = {
        totalPages: info.totalPages,
        sampledCount: info.sampledCount,
        avgChars: info.avgChars,
        scannedPages: info.scannedPages,
        formulaPages: info.formulaPages,
        warningReasons: info.warningReasons,
        allScanned: info.allScanned,
        hasFormulaOrGarbled: info.hasFormulaOrGarbled,
        fileName: info.fileName,
        defaultRange: info.defaultRange,
      };
      pdfPageRange.value = info.defaultRange;
      if (!textTitle.value.trim()) {
        textTitle.value = info.fileName.replace(/\.pdf$/i, '').slice(0, 200);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : props.wb.l('读取 PDF 失败，文件可能已加密或损坏。', 'Failed to read PDF.');
      sourceError.value = msg;
      props.wb.showToast(msg, true);
    } finally {
      pdfBusy.value = false;
    }
    return;
  }

  // 2) 图片：明确提示暂不支持图片识图
  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'].includes(ext)) {
    const msg = props.wb.l(
      '本工作台暂不支持图片识图，仅支持 .txt、.md、.docx 与普通电子文字 .pdf 文档；建议先将图片内容转为纯文本后再导入。',
      'Image OCR is not supported. Use .txt, .md, .docx, or text-layer .pdf files instead.',
    );
    sourceError.value = msg;
    props.wb.showToast(msg, true);
    return;
  }

  // 3) 纯文本文档 / .docx：走原有服务端无依赖提取
  if (file.size > 2 * 1024 * 1024) {
    const msg = props.wb.l('文档超过 2 MB 上限，请拆分或精简后再导入。', 'Document exceeds the 2 MB limit.');
    sourceError.value = msg;
    props.wb.showToast(msg, true);
    return;
  }
  if (!['txt', 'md', 'markdown', 'docx'].includes(ext)) {
    const msg = props.wb.l(
      '仅支持 .txt、.md、.docx 与普通电子文字 .pdf 文档；暂不支持旧版 .doc 或图片识图。',
      'Only .txt, .md, .docx, and standard text-layer .pdf files are supported.',
    );
    sourceError.value = msg;
    props.wb.showToast(msg, true);
    return;
  }
  clearPdfSession();
  try {
    const base64 = arrayBufferToBase64(await file.arrayBuffer());
    const res = await props.wb.request('/api/sources/import-file', {
      method: 'POST',
      body: { fileName: file.name, base64 },
    });
    if (!textTitle.value.trim()) textTitle.value = res.title || '';
    textContent.value = res.content || '';
    props.wb.showToast(res.exceedsLimit
      ? props.wb.l(`已提取 ${formatNumber(res.charCount)} 字，请删减至 20,000 字内再保存`, `Extracted ${formatNumber(res.charCount)} chars; please trim under 20,000 before saving`)
      : props.wb.l(`已提取 ${formatNumber(res.charCount)} 字，请核对后保存`, `Extracted ${formatNumber(res.charCount)} chars. Review and save.`));
  } catch (err) {
    const msg = err instanceof Error ? err.message : props.wb.l('读取文档失败。', 'Failed to import document.');
    sourceError.value = msg;
    props.wb.showToast(msg, true);
  }
}

async function runPdfExtraction() {
  const session = pdfSession.value;
  const pdfDoc = activePdfDoc;
  if (!session || !pdfDoc || pdfBusy.value || props.wb.busy.value) return;
  if (session.allScanned) return;
  if (session.hasFormulaOrGarbled && !pdfAllowRisky.value) return;

  sourceError.value = '';
  let pages;
  try {
    pages = parsePageRanges(pdfPageRange.value, session.totalPages, 50);
  } catch (err) {
    sourceError.value = err instanceof Error ? err.message : props.wb.l('页码范围无效。', 'Invalid page range.');
    return;
  }

  pdfBusy.value = true;
  try {
    const { text, scannedPages, formulaPages, warningReasons, allScanned } = await extractPdfTextPages(pdfDoc, pages);
    if (!text || allScanned) {
      throw new Error(props.wb.l(
        '所选页码未检测到有效电子文字层（疑似扫描件或纯图片）。本工作台仅支持普通电子文字 PDF，暂无法识别；建议先转为纯文本或 Markdown 后再导入。',
        'No text layer found in selected pages (likely scanned/image-only).',
      ));
    }
    if (formulaPages.length > 0 && !pdfAllowRisky.value) {
      pdfSession.value = {
        ...session,
        formulaPages: [...new Set([...(session.formulaPages || []), ...formulaPages])].sort((a, b) => a - b),
        warningReasons: [...new Set([...(session.warningReasons || []), ...warningReasons])],
        hasFormulaOrGarbled: true,
      };
      props.wb.showToast(props.wb.l(
        `所选第 ${formatPageList(formulaPages)} 页检测到公式或疑似乱码，请查看提示并确认后再提取`,
        `Pages ${formatPageList(formulaPages)} contain formulas/garbled text. Confirm warning to proceed.`,
      ), true);
      return;
    }

    if (!textTitle.value.trim()) textTitle.value = session.fileName.replace(/\.pdf$/i, '').slice(0, 200);
    textContent.value = text;
    clearPdfSession();
    const skippedHint = scannedPages.length
      ? props.wb.l(`（已跳过第 ${formatPageList(scannedPages)} 页无文字页）`, ` (skipped blank pages: ${formatPageList(scannedPages)})`)
      : '';
    props.wb.showToast(props.wb.l(
      `已免费提取 ${formatNumber([...text].length)} 字${skippedHint}，请核对后保存`,
      `Extracted ${formatNumber([...text].length)} chars${skippedHint}. Review and save.`,
    ));
  } catch (err) {
    const msg = err instanceof Error ? err.message : props.wb.l('PDF 提取失败。', 'PDF extraction failed.');
    sourceError.value = msg;
    props.wb.showToast(msg, true);
  } finally {
    pdfBusy.value = false;
  }
}

function submitTextSource() {
  const title = textTitle.value.trim();
  const content = textContent.value.trim();
  props.wb.runAction(sourceError, async () => {
    if (!title || !content) throw new Error(props.wb.l('请填写资料标题和正文。', 'Please provide title and content.'));
    if ([...content].length > 20000) throw new Error(props.wb.l('资料正文超出 20,000 字上限，请先删减后再保存。', 'Content exceeds the 20,000-character limit.'));
    await props.wb.writeState('/api/sources', 'POST', { title, content, sourceType: 'text' });
    textTitle.value = '';
    textContent.value = '';
    props.wb.sourceTab.value = 'all';
    props.wb.showToast(props.wb.l('已保存到知识库', 'Saved to Knowledge Base'));
  });
}

function cleanSubtitleToTranscript(raw) {
  if (!raw || typeof raw !== 'string') return { title: '', content: '' };
  const t = raw.replace(/^WEBVTT[^\n]*\n+/i, '')
    .replace(/^\d+[\r\n]+(?=\d{1,2}:\d{2})/gm, '')
    .replace(/^\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,\.]\d{3}[^\r\n]*$/gm, '')
    .replace(/^\d{1,2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}[,\.]\d{3}[^\r\n]*$/gm, '')
    .replace(/^\s*\d+\s*$/gm, '')
    .replace(/<\/?\d{2}:\d{2}[^>]*>/g, '');
  const cleaned = t.split(/\r?\n/).map(l => l.trim()).filter(Boolean).join(' ');
  const first = (cleaned.split(/[。！？!?]/)[0] || '').trim();
  const title = first.length >= 3 ? (first.length > 35 ? `${first.slice(0, 34)}…` : first) : '短视频口播文案';
  return { title, content: cleaned };
}

function triggerSubPick() {
  if (!props.wb.busy.value) subFileInput.value?.click();
}

function onSubPicked(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (file) handleSubtitleFile(file);
}

function onSubDrop(e) {
  subDragOver.value = false;
  const file = e.dataTransfer?.files?.[0];
  if (file) handleSubtitleFile(file);
}

async function handleSubtitleFile(file) {
  try {
    const { title, content } = cleanSubtitleToTranscript(await file.text());
    if (!content) return props.wb.showToast(props.wb.l('未提取到有效字幕文本', 'No valid subtitle text found'), true);
    subTitle.value = title;
    subContent.value = content;
    props.wb.showToast(props.wb.l(`已提取 ${content.length} 字口播台词`, `Extracted ${content.length} chars of transcript`));
  } catch (err) {
    props.wb.showToast(props.wb.l(`读取字幕失败：${err.message}`, `Failed to read subtitle: ${err.message}`), true);
  }
}

function submitSubtitleSource() {
  const title = subTitle.value.trim();
  const content = subContent.value.trim();
  if (!title || !content) {
    subtitleError.value = props.wb.l('请填写标题和口播正文。', 'Please provide title and transcript.');
    return;
  }
  props.wb.runAction(subtitleError, async () => {
    await props.wb.writeState('/api/sources', 'POST', { title, content, sourceType: 'video_transcript' });
    subTitle.value = '';
    subContent.value = '';
    props.wb.sourceTab.value = 'all';
    props.wb.showToast(props.wb.l('已保存到知识库', 'Saved to Knowledge Base'));
  });
}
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

.ios-seg-btn:hover {
  background: var(--bg-hover-subtle);
  color: var(--text-secondary);
}

.ios-seg-btn.active {
  color: var(--text-primary);
  font-weight: 600;
}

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

.filter-pill-btn {
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.16s ease;
}

.filter-pill-btn.active {
  background: var(--bg-active-subtle);
  color: var(--text-primary);
  border-color: transparent;
}

.pdf-import-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
}

.pdf-controls-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.pdf-risk-check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--text-secondary);
  cursor: pointer;
  user-select: none;
}

.pdf-risk-check input[type="checkbox"] {
  accent-color: var(--accent);
  width: 14px;
  height: 14px;
  cursor: pointer;
}

.edit-source-card {
  width: min(640px, calc(100vw - 32px));
  max-height: 88vh;
  overflow-y: auto;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  box-shadow: var(--shadow-float);
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
