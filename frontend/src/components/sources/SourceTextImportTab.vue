<template>
  <div id="source-tab-text" style="display:flex;flex-direction:column;gap:14px;">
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
</template>

<script setup>
import { ref, computed, watch, onBeforeUnmount } from 'vue';
import { NTag, NButton, NInput, NAlert } from 'naive-ui';
import { formatNumber, arrayBufferToBase64 } from '../../composables/workbench/workbenchFormatters.js';
import { parsePageRanges, inspectPdfFile, extractPdfTextPages } from '../../utils/pdfImport.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const textDragOver = ref(false);
const textTitle = ref('');
const textContent = ref('');
const sourceError = ref('');
const docFileInput = ref(null);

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

function formatPageList(pages) {
  if (!Array.isArray(pages) || !pages.length) return '';
  if (pages.length <= 6) return pages.join(props.wb.isEn.value ? ', ' : '、');
  return props.wb.isEn.value
    ? `${pages.slice(0, 6).join(', ')} (${pages.length} total)`
    : `${pages.slice(0, 6).join('、')} 等 ${pages.length}`;
}

function clearPdfSession() {
  pdfSession.value = null;
  pdfAllowRisky.value = false;
  const task = activePdfTask;
  const doc = activePdfDoc;
  activePdfTask = null;
  activePdfDoc = null;
  if (task && typeof task.destroy === 'function') {
    try { void task.destroy(); } catch (err) { console.debug('[sources] pdf task destroy skipped', err); }
  } else if (doc && typeof doc.destroy === 'function') {
    try { void doc.destroy(); } catch (err) { console.debug('[sources] pdf doc destroy skipped', err); }
  }
}

onBeforeUnmount(() => {
  clearPdfSession();
});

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

  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'].includes(ext)) {
    const msg = props.wb.l(
      '本工作台暂不支持图片识图，仅支持 .txt、.md、.docx 与普通电子文字 .pdf 文档；建议先将图片内容转为纯文本后再导入。',
      'Image OCR is not supported. Use .txt, .md, .docx, or text-layer .pdf files instead.',
    );
    sourceError.value = msg;
    props.wb.showToast(msg, true);
    return;
  }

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
</script>

<style scoped>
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
</style>
