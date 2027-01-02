<template>
  <section id="page-report" class="page-shell" aria-labelledby="report-title">
    <div class="ios-header-row">
      <n-tabs type="segment" :value="'report'" style="max-width:160px;">
        <n-tab name="report">{{ wb.l('数据复盘', 'Analytics') }}</n-tab>
      </n-tabs>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        <n-button id="report-go-diagnose-btn" type="primary" secondary size="small" @click="wb.navigate('diagnose')">{{ wb.l('去 AI 诊断', 'AI Diagnose') }}</n-button>
        <n-button size="small" quaternary @click="wb.navigate('publish')">{{ wb.l('查看已发布记录', 'Published Posts') }}</n-button>
        <n-button id="refresh-report" secondary size="small" :disabled="wb.busy.value || wb.reportLoading.value" @click="wb.loadReport()">
          {{ wb.l('刷新数据', 'Refresh') }}
        </n-button>
      </div>
    </div>

    <!-- 1. 核心统计与全漏斗概览 -->
    <div class="ios-card report-card-guard">
      <h1 id="report-title" class="sr-only" tabindex="-1">{{ wb.l('数据复盘', 'Analytics') }}</h1>

      <div v-if="wb.reportLoading.value" id="report-loading" class="muted-label" role="status">{{ wb.l('正在读取数据…', 'Loading analytics…') }}</div>
      <p v-if="wb.reportError.value" id="report-error" class="form-error" role="alert">{{ wb.reportError.value }}</p>

      <div id="report-stats" class="stat-row">
        <div class="stat-box"><span>{{ wb.l('已发布', 'Published') }}</span><strong>{{ rep ? formatNumber(rep.publishedCount) : '—' }}</strong></div>
        <div class="stat-box"><span>{{ wb.l('总浏览', 'Total Views') }}</span><strong>{{ rep ? formatNumber(rep.totals.views) : '—' }}</strong></div>
        <div class="stat-box"><span>{{ wb.l('总互动', 'Interactions') }}</span><strong>{{ rep ? formatNumber(totalInteractions) : '—' }}</strong></div>
        <div class="stat-box"><span>{{ wb.l('综合互动率', 'Engagement Rate') }}</span><strong>{{ rep ? formatRate(rep.interactionRate) : '—' }}</strong></div>
      </div>

      <div id="report-funnel-stats" class="funnel-stat-row">
        <div class="funnel-box">
          <span>{{ wb.l('累计曝光', 'Impressions') }}</span>
          <strong>{{ rep?.funnelTotals?.impressionsCount ? formatNumber(rep.funnelTotals.impressions) : '—' }}</strong>
        </div>
        <div class="funnel-box">
          <span>{{ wb.l('平均封面点击率', 'Avg Cover CTR') }}</span>
          <strong>{{ rep?.funnelTotals?.ctrMeasuredCount ? formatRate(rep.funnelTotals.avgCoverCtr) : '—' }}</strong>
        </div>
        <div class="funnel-box">
          <span>{{ wb.l('累计涨粉 / 分享', 'Followers / Shares') }}</span>
          <strong>{{ rep?.measuredCount ? `${formatNumber(rep.funnelTotals?.newFollowers ?? 0)} / ${formatNumber(rep.funnelTotals?.shares ?? 0)}` : '—' }}</strong>
        </div>
        <div class="funnel-box">
          <span>{{ wb.l('平均观看时长', 'Avg Read Time') }}</span>
          <strong>{{ rep?.funnelTotals?.watchMeasuredCount ? `${rep.funnelTotals.avgWatchSeconds}s` : '—' }}</strong>
        </div>
      </div>
    </div>

    <!-- 2. 一键文件导入小红书后台数据 -->
    <div id="xhs-import-card" class="ios-card report-card-guard">
      <div class="ios-header-row" style="margin-bottom:8px;">
        <div>
          <h2 style="font-size:15.5px;font-weight:600;margin:0;">{{ wb.l('导入小红书导出文件', 'Import Platform Metrics') }}</h2>
          <p class="muted-label" style="margin:4px 0 0;">
            {{ wb.l('上传小红书「导出数据」的 .xlsx / .csv 文件，仅本机解析，不保存 Cookie。', 'Upload exported .xlsx / .csv metrics locally. No platform cookies required.') }}
          </p>
        </div>
      </div>

      <div
        id="xhs-import-dropzone"
        class="import-drop-zone"
        :class="{ 'is-dragover': importDragOver }"
        @dragover.prevent="importDragOver = true"
        @dragleave.prevent="importDragOver = false"
        @drop.prevent="onImportDrop"
      >
        <input
          id="xhs-import-file-input"
          ref="metricsFileInput"
          type="file"
          accept=".xlsx,.csv,.tsv,.txt"
          style="display:none;"
          @change="onMetricsFilePicked"
        />
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;flex-wrap:wrap;">
          <div>
            <p style="margin:0 0 4px;font-size:13.5px;font-weight:500;">{{ wb.l('拖放文件到此区域，或点击选择导出表格', 'Drop file here or select a metrics spreadsheet') }}</p>
            <p class="muted-label" style="margin:0;">{{ wb.l('支持 ≤ 2 MB 的 .xlsx / .csv，导入前可弹窗核对对齐', 'Supports .xlsx / .csv up to 2 MB with 1-to-1 preview alignment') }}</p>
          </div>
          <n-button id="xhs-import-file-btn" type="primary" secondary size="small" :disabled="wb.busy.value || previewLoading" @click="triggerMetricsFile">
            {{ previewLoading ? wb.l('正在解析…', 'Parsing…') : wb.l('上传导出文件 (.xlsx / .csv)', 'Upload (.xlsx / .csv)') }}
          </n-button>
        </div>
      </div>

      <p v-if="importError" id="xhs-import-error" class="form-error" role="alert" style="margin-top:10px;">{{ importError }}</p>
    </div>

    <!-- 3. 全漏斗表现明细与统计提示 -->
    <div class="ios-card report-card-guard">
      <div class="ios-header-row" style="margin-bottom:8px;">
        <h2 style="font-size:15.5px;font-weight:600;margin:0;">{{ wb.l('内容表现明细', 'Post Performance') }}</h2>
        <span class="muted-label">{{ wb.l(`已录入 ${rep ? formatNumber(rep.measuredCount) : 0} / ${rep ? formatNumber(rep.publishedCount) : 0} 篇`, `${rep ? formatNumber(rep.measuredCount) : 0} / ${rep ? formatNumber(rep.publishedCount) : 0} measured`) }}</span>
      </div>

      <div v-if="rep?.best" id="best-item" class="ios-inset-panel" style="gap:4px;margin-bottom:10px;">
        <strong>当前表现参考：{{ rep.best.title }}</strong>
        <p class="muted-label" style="margin:0;">
          浏览 {{ formatNumber(rep.best.views) }} · 互动 {{ formatNumber(rep.best.interactions) }} · 互动率 {{ formatRate(rep.best.rate) }}
        </p>
      </div>

      <ul v-if="rep?.recommendations?.length" id="recommendations" style="padding-left:18px;font-size:13.5px;color:var(--text-secondary);line-height:1.65;margin:0 0 12px;">
        <li v-for="(msg, idx) in rep.recommendations" :key="idx">{{ msg }}</li>
      </ul>

      <div class="table-scroll">
        <table class="ios-table funnel-table">
          <thead>
            <tr>
              <th scope="col">{{ wb.l('内容（点击查看原稿）', 'Post (Click to View)') }}</th>
              <th scope="col">{{ wb.l('体裁/来源', 'Source') }}</th>
              <th scope="col">{{ wb.l('曝光', 'Impr.') }}</th>
              <th scope="col">{{ wb.l('浏览', 'Views') }}</th>
              <th scope="col">{{ wb.l('封面点击率', 'CTR') }}</th>
              <th scope="col">{{ wb.l('点赞', 'Likes') }}</th>
              <th scope="col">{{ wb.l('评论', 'Cmts') }}</th>
              <th scope="col">{{ wb.l('收藏', 'Saves') }}</th>
              <th scope="col">{{ wb.l('涨粉/分享', 'Foll./Shr.') }}</th>
              <th scope="col">{{ wb.l('时长', 'Time') }}</th>
              <th scope="col">{{ wb.l('互动率', 'Eng.') }}</th>
            </tr>
          </thead>
          <tbody id="report-rows">
            <tr v-if="!rep || !rep.rows?.length">
              <td colspan="11" class="muted-label">{{ rep ? '尚未导入小红书数据，请先上传 .xlsx / .csv 导出文件' : '暂无指标记录' }}</td>
            </tr>
            <tr v-for="row in rep?.rows || []" v-else :key="row.id">
              <td>
                <button type="button" class="table-link-btn" @click="wb.openItem(row.id, { allowPublished: true })">
                  {{ row.publishedTitle || row.title }}
                </button>
                <div v-if="row.publishedTitle && row.publishedTitle !== row.title" class="muted-label" style="font-size:11.5px;">
                  原草稿：{{ row.title }}
                </div>
              </td>
              <td class="muted-label" style="white-space:nowrap;">
                {{ [row.noteFormat, row.externalRecord ? '外部导入' : '工作台'].filter(Boolean).join(' · ') }}
              </td>
              <td>{{ row.impressions !== null ? formatNumber(row.impressions) : '—' }}</td>
              <td>{{ formatNumber(row.views) }}</td>
              <td>{{ row.coverCtr !== null ? formatRate(row.coverCtr) : '—' }}</td>
              <td>{{ formatNumber(row.likes) }}</td>
              <td>{{ formatNumber(row.comments) }}</td>
              <td>{{ formatNumber(row.saves) }}</td>
              <td>{{ formatNumber(row.newFollowers ?? 0) }} / {{ formatNumber(row.shares ?? 0) }}</td>
              <td>{{ row.avgWatchSeconds !== null ? `${row.avgWatchSeconds}s` : '—' }}</td>
              <td>{{ formatRate(row.rate) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 4. 文件导入预览与手动对齐弹窗 -->
    <n-modal
      v-model:show="importPreviewOpen"
      preset="card"
      title="核对并对齐小红书导出数据"
      style="width:min(980px, 95vw);"
      :mask-closable="!wb.busy.value"
    >
      <div id="xhs-import-preview-body" style="display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
          <span class="muted-label">
            共解析 {{ previewSummary.total }} 条 · 对齐已有已发布 {{ previewSummary.matchedPublished }} 条 · 新增外部记录 {{ previewSummary.selectedExternal }} 条
          </span>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <n-button size="tiny" secondary @click="toggleAllExternal(true)">全选未匹配外部记录</n-button>
            <n-button size="tiny" quaternary @click="toggleAllExternal(false)">取消外部新增</n-button>
          </div>
        </div>

        <div class="table-scroll" style="max-height:54vh;overflow-y:auto;">
          <table class="ios-table">
            <thead>
              <tr>
                <th scope="col" style="width:54px;">行/选</th>
                <th scope="col">小红书标题与发布时间</th>
                <th scope="col">曝光 / 观看 / 互动</th>
                <th scope="col" style="min-width:270px;">关联工作台笔记（含已发布 / 待发布）</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, idx) in previewRows"
                :key="idx"
                :class="{ 'preview-row-conflict': conflictRowPeers(idx).length > 0 }"
              >
                <td style="white-space:nowrap;">
                  <div style="display:flex;align-items:center;gap:6px;">
                    <n-checkbox v-model:checked="row.checked" />
                    <span class="muted-label" style="font-size:12px;">#{{ idx + 1 }}</span>
                  </div>
                </td>
                <td>
                  <div style="font-weight:500;">{{ row.title }}</div>
                  <div class="muted-label" style="font-size:12px;">
                    {{ row.publishedAt ? formatDate(row.publishedAt) : '时间未标明' }}
                    <span v-if="row.noteFormat"> · {{ row.noteFormat }}</span>
                  </div>
                </td>
                <td style="white-space:nowrap;">
                  <div>曝光 {{ row.impressions !== null ? formatNumber(row.impressions) : '—' }} · 观看 {{ formatNumber(row.views) }} · 点击 {{ row.coverCtr !== null ? formatRate(row.coverCtr) : '—' }}</div>
                  <div class="muted-label" style="font-size:12px;">
                    赞{{ row.likes }} · 评{{ row.comments }} · 藏{{ row.saves }} · 粉{{ row.newFollowers ?? 0 }} · {{ row.avgWatchSeconds !== null ? `${row.avgWatchSeconds}s` : '—' }}
                  </div>
                </td>
                <td>
                  <n-select
                    size="small"
                    filterable
                    :status="conflictRowPeers(idx).length > 0 ? 'error' : undefined"
                    :value="row.selectedTargetId"
                    :options="alignmentOptionsForRow(idx)"
                    :consistent-menu-width="false"
                    :disabled="wb.busy.value"
                    @update:value="val => onAlignmentChange(row, val)"
                  />
                  <div class="muted-label" style="font-size:11.5px;margin-top:4px;display:flex;align-items:center;gap:4px;flex-wrap:wrap;">
                    <n-tag v-if="conflictRowPeers(idx).length > 0" size="tiny" type="error" :bordered="false">
                      与第 {{ conflictRowPeers(idx).join('、') }} 行选重，请改选或取消勾选
                    </n-tag>
                    <template v-else-if="row.selectedTargetId !== '__external__'">
                      <n-tag size="tiny" type="success" :bordered="false">
                        {{ autoMatchLabel(row) }}
                      </n-tag>
                      <span v-if="willRememberAlias(row)">保存时记住此小红书标题别名</span>
                    </template>
                    <template v-else-if="row.matchedItemId && !['published', 'approved'].includes(row.matchedItemStatus)">
                      <span>命中未审核确认草稿「{{ row.matchedItemTitle }}」，需先确认入待发布，当前按外部记录处理</span>
                    </template>
                    <template v-else>
                      <span>未匹配工作台已发布或待发布记录，可直接存为外部历史</span>
                    </template>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding-top:4px;">
          <div style="flex:1;min-width:200px;">
            <p v-if="duplicateTargetWarning" class="form-error" role="alert" style="margin:0;padding:6px 10px;font-size:12.5px;">
              {{ duplicateTargetWarning }}
            </p>
          </div>
          <div style="display:flex;gap:10px;">
            <n-button size="small" secondary :disabled="wb.busy.value" @click="importPreviewOpen = false">取消</n-button>
            <n-button
              id="confirm-import-apply-btn"
              size="small"
              type="primary"
              :disabled="wb.busy.value || previewSelectedCount === 0 || Boolean(duplicateTargetWarning)"
              @click="confirmApplyImport"
            >
              确认导入 ({{ previewSelectedCount }} 条)
            </n-button>
          </div>
        </div>
      </div>
    </n-modal>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { NTabs, NTab, NButton, NSelect, NTag, NModal, NCheckbox } from 'naive-ui';
import {
  formatDate,
  formatNumber,
  formatRate,
  arrayBufferToBase64,
} from '../composables/workbench/workbenchFormatters.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

// 文件批量导入状态
const metricsFileInput = ref(null);
const importDragOver = ref(false);
const previewLoading = ref(false);
const importError = ref('');
const importPreviewOpen = ref(false);
const previewSourceKind = ref('xiaohongshu_export');
const previewRows = ref([]);

const rep = computed(() => props.wb.report.value);
const totalInteractions = computed(() => {
  const t = rep.value?.totals;
  return t ? t.likes + t.comments + t.saves : 0;
});

const alignableWorkbenchItems = computed(() => {
  return (props.wb.state.value?.items || []).filter(item => ['published', 'approved'].includes(item.status) && !item.archived);
});

function alignmentOptionsForRow(rowIdx) {
  const occupiedBy = new Map();
  previewRows.value.forEach((other, idx) => {
    if (idx !== rowIdx && other.checked && other.selectedTargetId !== '__external__') {
      if (!occupiedBy.has(other.selectedTargetId)) {
        occupiedBy.set(other.selectedTargetId, idx + 1);
      }
    }
  });

  return [
    { label: '➕ 新增为外部复盘记录（仅数据表）', value: '__external__' },
    ...alignableWorkbenchItems.value.map(item => {
      const hasAlias = Boolean(item.publishedTitle && item.publishedTitle !== item.title);
      const baseLabel = hasAlias
        ? `${item.publishedTitle}（原草稿：${item.title}）`
        : item.title;
      let cleanLabel = baseLabel;
      if (item.externalRecord) cleanLabel = `${baseLabel} [外部导入]`;
      else if (item.status === 'approved') cleanLabel = `${baseLabel} [待发布]`;
      const holderRow = occupiedBy.get(item.id);
      return {
        label: holderRow ? `${cleanLabel}（第 ${holderRow} 行已选）` : cleanLabel,
        value: item.id,
        disabled: Boolean(holderRow),
      };
    }),
  ];
}

const previewSummary = computed(() => {
  const rows = previewRows.value;
  return {
    total: rows.length,
    matchedPublished: rows.filter(r => r.checked && r.selectedTargetId !== '__external__').length,
    selectedExternal: rows.filter(r => r.checked && r.selectedTargetId === '__external__').length,
  };
});

const previewSelectedCount = computed(() => previewRows.value.filter(r => r.checked).length);

const targetRowGroups = computed(() => {
  const groups = new Map();
  previewRows.value.forEach((r, idx) => {
    if (!r.checked || r.selectedTargetId === '__external__') return;
    if (!groups.has(r.selectedTargetId)) groups.set(r.selectedTargetId, []);
    groups.get(r.selectedTargetId).push(idx);
  });
  return groups;
});

function conflictRowPeers(rowIdx) {
  const row = previewRows.value[rowIdx];
  if (!row || !row.checked || row.selectedTargetId === '__external__') return [];
  const group = targetRowGroups.value.get(row.selectedTargetId) || [];
  if (group.length <= 1) return [];
  return group.filter(i => i !== rowIdx).map(i => i + 1);
}

const duplicateTargetWarning = computed(() => {
  for (const [targetId, group] of targetRowGroups.value.entries()) {
    if (group.length > 1) {
      const target = alignableWorkbenchItems.value.find(i => i.id === targetId);
      const rowLabels = group.map(i => `第 ${i + 1} 行`).join('与');
      return `${rowLabels}选择了同一篇笔记「${target?.publishedTitle || target?.title || targetId}」，请修改其中一行。`;
    }
  }
  return '';
});

function autoMatchLabel(row) {
  const target = alignableWorkbenchItems.value.find(i => i.id === row.selectedTargetId);
  if (target?.status === 'approved') {
    return '待发布 · 导入将自动标为已发布';
  }
  if (row.selectedTargetId === row.matchedItemId && row.matchedItemStatus === 'published') {
    if (row.matchType === 'exact') {
      return row.matchedVia === 'publishedTitle' ? '按发布标题精确匹配' : '精确匹配';
    }
    return `模糊匹配 ${row.similarity}%`;
  }
  return '手动对齐';
}

function willRememberAlias(row) {
  if (row.selectedTargetId === '__external__') return false;
  const target = alignableWorkbenchItems.value.find(i => i.id === row.selectedTargetId);
  if (!target || target.externalRecord) return false;
  return row.title !== target.title && row.title !== target.publishedTitle;
}

function onAlignmentChange(row, val) {
  row.selectedTargetId = val;
  row.checked = true;
}

function triggerMetricsFile() {
  if (!props.wb.busy.value && !previewLoading.value) {
    metricsFileInput.value?.click();
  }
}

function onMetricsFilePicked(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (file) runFilePreviewRequest(file);
}

function onImportDrop(e) {
  importDragOver.value = false;
  const file = e.dataTransfer?.files?.[0];
  if (file) runFilePreviewRequest(file);
}

async function runFilePreviewRequest(file) {
  if (!file || previewLoading.value || props.wb.busy.value) return;
  importError.value = '';
  previewLoading.value = true;
  try {
    if (file.size > 2 * 1024 * 1024) {
      throw new Error('表格文件超过 2 MB 上限，请拆分后再导入。');
    }
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    if (!['xlsx', 'csv', 'tsv', 'txt'].includes(ext)) {
      throw new Error('仅支持 .xlsx、.csv（或 .tsv/.txt）导出表格文件。');
    }
    const base64 = arrayBufferToBase64(await file.arrayBuffer());
    const res = await props.wb.request('/api/report/import-preview', {
      method: 'POST',
      body: { fileName: file.name, base64 },
    });
    previewSourceKind.value = res.sourceKind || 'xiaohongshu_export';
    previewRows.value = (res.rows || []).map(row => {
      const autoMatched = Boolean(row.matchedItemId && ['published', 'approved'].includes(row.matchedItemStatus));
      return {
        ...row,
        selectedTargetId: autoMatched ? row.matchedItemId : '__external__',
        checked: true,
      };
    });
    importPreviewOpen.value = true;
  } catch (err) {
    const msg = err instanceof Error ? err.message : '解析小红书表格失败。';
    importError.value = msg;
    props.wb.showToast(msg, true);
  } finally {
    previewLoading.value = false;
  }
}

function toggleAllExternal(checked) {
  for (const row of previewRows.value) {
    if (row.selectedTargetId === '__external__') {
      row.checked = checked;
    }
  }
}

function confirmApplyImport() {
  if (duplicateTargetWarning.value) return;
  const selected = previewRows.value.filter(r => r.checked);
  if (!selected.length) return;
  props.wb.runAction(importError, async () => {
    const updates = [];
    const createExternal = [];
    for (const row of selected) {
      const metricsFields = {
        views: row.views,
        likes: row.likes,
        comments: row.comments,
        saves: row.saves,
        impressions: row.impressions,
        coverCtr: row.coverCtr,
        shares: row.shares,
        newFollowers: row.newFollowers,
        avgWatchSeconds: row.avgWatchSeconds,
        danmaku: row.danmaku,
        noteFormat: row.noteFormat || '',
      };
      if (row.selectedTargetId && row.selectedTargetId !== '__external__') {
        updates.push({
          itemId: row.selectedTargetId,
          title: row.title,
          publishedAt: row.publishedAt,
          bindPublishedTitle: willRememberAlias(row),
          ...metricsFields,
        });
      } else {
        createExternal.push({
          title: row.title,
          publishedAt: row.publishedAt,
          ...metricsFields,
        });
      }
    }

    await props.wb.writeState('/api/report/import-apply', 'POST', {
      sourceKind: previewSourceKind.value,
      updates,
      createExternal,
    });
    importPreviewOpen.value = false;
    props.wb.invalidateReport();
    await props.wb.loadReport();
    props.wb.showToast(`已导入：对齐更新 ${updates.length} 条，新增外部复盘记录 ${createExternal.length} 条`);
  });
}
</script>

<style scoped>
.report-card-guard {
  min-width: 0;
  overflow-x: hidden;
}

.funnel-stat-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 10px;
}

.funnel-box {
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  border-radius: 12px;
  padding: 10px 14px;
}

.funnel-box span {
  display: block;
  font-size: 12px;
  color: var(--text-muted);
  margin-bottom: 2px;
}

.funnel-box strong {
  font-size: 17px;
  font-weight: 600;
  color: var(--text-primary);
}

.import-drop-zone {
  border: 1.5px dashed var(--border-strong);
  border-radius: 12px;
  padding: 16px;
  background: var(--bg-inset);
  display: flex;
  align-items: center;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.import-drop-zone.is-dragover {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.funnel-table {
  min-width: 780px;
}

.table-link-btn {
  border: none;
  background: transparent;
  padding: 0;
  color: var(--accent);
  font-weight: 500;
  font-size: 13.5px;
  text-align: left;
  cursor: pointer;
}

.table-link-btn:hover {
  text-decoration: underline;
}

.preview-row-conflict td {
  background: var(--err-bg);
}

@media (max-width: 820px) {
  .funnel-stat-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .funnel-stat-row {
    grid-template-columns: 1fr;
  }
}
</style>
