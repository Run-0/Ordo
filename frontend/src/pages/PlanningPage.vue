<template>
  <section id="page-planning" class="page-shell" aria-labelledby="planning-title">
    <div class="ios-header-row">
      <n-tabs type="segment" :value="'planning'" style="max-width:180px;">
        <n-tab name="planning">{{ wb.l('待写选题', 'Topic Queue') }}</n-tab>
      </n-tabs>
    </div>

    <div class="ios-card">
      <div class="ios-header-row">
        <h1 id="planning-title" class="ios-page-title" tabindex="-1">{{ wb.l('当前未发布队列', 'Unpublished Queue') }}</h1>
        <n-button id="manual-topic-btn" secondary size="small" :disabled="wb.busy.value" @click="toggleManualPanel">
          {{ wb.l('手动加一条', 'Add Topic') }}
        </n-button>
      </div>

      <!-- AI 选题工具条 -->
      <div class="ai-suggest-toolbar">
        <div style="flex:1;min-width:160px;">
          <label class="sr-only" for="ai-plan-focus">{{ wb.l('本轮选题范围陈述（选填）', 'Topic focus (optional)') }}</label>
          <n-input
            v-model:value="focusInput"
            :placeholder="wb.l('聚焦方向（选填）', 'Focus direction (optional)')"
            :input-props="{ id: 'ai-plan-focus', maxlength: 200 }"
            :disabled="wb.busy.value"
          />
        </div>
        <div class="ai-suggest-controls">
          <label class="plan-unused-toggle" for="ai-plan-unused-only">
            <n-switch
              id="ai-plan-unused-only"
              v-model:value="unusedOnly"
              size="small"
              :disabled="wb.busy.value || wb.aiTask.active"
            />
            <span>{{ wb.l('仅用未写过资料', 'Unused only') }}</span>
          </label>
          <label class="sr-only" for="plan-count">{{ wb.l('生成数量', 'Count') }}</label>
          <n-select
            id="plan-count"
            v-model:value="planCount"
            :options="planCountOptions"
            size="small"
            style="width:94px;"
            :disabled="wb.busy.value"
          />
          <ModelSelector id="plan-model-selector" :wb="wb" />
          <n-button id="ai-plan-btn" type="primary" size="small" :loading="wb.aiTask.active && wb.aiTask.page === 'planning'" :disabled="wb.busy.value || wb.aiTask.active" @click="triggerAiPlan">
            {{ (wb.aiTask.active && wb.aiTask.page === 'planning')
              ? wb.l(`正在规划 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Planning (${wb.formatElapsed(wb.aiTask.elapsedSec)})`)
              : wb.l('生成选题建议', 'Suggest Topics') }}
          </n-button>
        </div>
      </div>

      <p v-if="planError" id="plan-error" class="form-error" role="alert">{{ planError }}</p>

      <AiThinkingCard
        v-if="wb.aiTask.active && wb.aiTask.page === 'planning'"
        :label="wb.aiTask.label"
        :steps="wb.aiTask.steps"
        :elapsed-sec="wb.aiTask.elapsedSec"
        :recovered="wb.aiTask.recovered"
        :model-label="wb.activeModelLabel.value"
        :cancelling="wb.aiTask.cancelling"
        compact
        @cancel="wb.cancelActiveAiTask()"
      />

      <!-- 手动加一条 -->
      <div v-if="manualOpen" id="manual-topic-panel" class="ios-inset-panel">
        <div class="ios-header-row">
          <strong>{{ wb.l('手动添加新选题', 'Add New Topic') }}</strong>
          <n-button id="manual-topic-close" quaternary size="small" @click="closeManualPanel">{{ wb.l('取消', 'Cancel') }}</n-button>
        </div>
        <form id="manual-topic-form" style="display:flex;flex-direction:column;gap:12px;" @submit.prevent="submitManualTopic">
          <div>
            <label for="manual-topic-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">{{ wb.l('选题标题', 'Topic Title') }}</label>
            <n-input
              v-model:value="manualTitle"
              :placeholder="wb.l('输入选题标题', 'Enter topic title')"
              :input-props="{ id: 'manual-topic-title', required: true, maxlength: 200 }"
              :disabled="wb.busy.value"
            />
          </div>
          <div>
            <label for="manual-topic-angle" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">{{ wb.l('切入角度或备注（选填）', 'Angle / Notes (optional)') }}</label>
            <n-input
              v-model:value="manualAngle"
              :placeholder="wb.l('输入切入角度（选填）', 'Enter angle or notes (optional)')"
              :input-props="{ id: 'manual-topic-angle', maxlength: 500 }"
              :disabled="wb.busy.value"
            />
          </div>
          <div>
            <label for="manual-topic-sources" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">{{ wb.l('参考资料（选填）', 'Reference Sources (optional)') }}</label>
            <n-select
              id="manual-topic-sources"
              v-model:value="manualSourceIds"
              multiple
              filterable
              clearable
              :max-tag-count="3"
              :options="sourceSelectOptions"
              :placeholder="wb.l('可顺手绑定知识库资料', 'Bind sources from Knowledge Base')"
              :disabled="wb.busy.value"
            />
          </div>
          <p v-if="manualError" id="manual-topic-error" class="form-error" role="alert">{{ manualError }}</p>
          <div>
            <n-button id="manual-topic-submit" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value">
              {{ wb.l('加入待写队列', 'Add to Queue') }}
            </n-button>
          </div>
        </form>
      </div>

      <!-- AI 选题候选框 -->
      <div v-if="candidates.length" id="ai-plan-panel" class="ios-inset-panel">
        <div class="ios-header-row">
          <strong id="ai-plan-summary">{{ planSummary || '智能体推荐选题' }}</strong>
          <n-button id="ai-plan-close" quaternary size="small" @click="closeCandidates">收起</n-button>
        </div>

        <div v-if="hasOverlapNotice" id="ai-plan-overlap-banner" class="overlap-banner" role="region" aria-label="知识库重叠与历史避重提示">
          <div class="ios-header-row">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <n-tag id="ai-plan-overlap-badge" type="warning" size="small" round>{{ overlapBadgeText }}</n-tag>
              <span style="font-size:13px;color:var(--text-secondary);">{{ overlapSummaryText }}</span>
            </div>
            <n-button id="toggle-overlap-details" quaternary size="tiny" @click="overlapExpanded = !overlapExpanded">
              {{ overlapExpanded ? '收起对照' : '查看详情' }}
            </n-button>
          </div>

          <div v-show="overlapExpanded" id="ai-plan-overlap-details" style="display:flex;flex-direction:column;gap:6px;margin-top:4px;padding-top:8px;border-top:1px solid rgba(250,173,20,0.2);">
            <p v-for="(ov, i) in overlapReport.sourceOverlaps" :key="'ov-' + i" class="overlap-detail-line">
              <strong>资料重叠（{{ ov.similarity }}%）：</strong>《{{ ov.sourceATitle }}》与《{{ ov.sourceBTitle }}》均包含相似片段「{{ ov.excerpt }}」
            </p>
            <p v-for="(av, i) in overlapReport.coveredAvoided" :key="'av-' + i" class="overlap-detail-line">
              <strong>已写避重（{{ av.similarity }}%）：</strong>已优先避开与{{ statusLabel(av.status) }}「{{ av.title }}」重合的《{{ av.sourceTitle }}》片段「{{ av.excerpt }}」
            </p>
          </div>
        </div>

        <div id="ai-plan-candidates" class="ios-list">
          <div
            v-for="(cand, idx) in candidates"
            :key="idx"
            class="candidate-card"
            :class="{ selected: cand.checked, 'has-duplicate-risk': cand.overlapInfo?.duplicateRisk }"
          >
            <div style="display:flex;align-items:center;gap:10px;font-size:15px;font-weight:600;flex-wrap:wrap;">
              <input :id="'cand-' + idx" v-model="cand.checked" type="checkbox" class="ios-checkbox" />
              <label :for="'cand-' + idx" style="cursor:pointer;">{{ cand.title }}</label>
              <EvidenceBadge
                v-if="cand.evidenceGrade"
                :wb="wb"
                :grade="cand.evidenceGrade"
                :source-count="cand.sourceIds?.length || 0"
              />
            </div>
            <div v-if="cand.overlapInfo?.duplicateRisk || cand.overlapInfo?.overlappingSources?.length" style="display:flex;flex-wrap:wrap;gap:6px;">
              <n-tag
                v-for="sim in (cand.overlapInfo?.similarItems || [])"
                :key="sim.id"
                size="small"
                type="error"
                round
                :bordered="false"
                class="cand-duplicate-tag"
              >
                疑似撞车：与{{ statusLabel(sim.status) }}「{{ sim.title }}」相似 {{ sim.similarity }}% · 已默认取消勾选
              </n-tag>
              <n-tag
                v-for="ov in (cand.overlapInfo?.overlappingSources || [])"
                :key="ov.sourceAId + '-' + ov.sourceBId"
                size="small"
                type="warning"
                round
                :bordered="false"
                class="cand-overlap-source-tag"
              >
                资料重叠：{{ ov.sourceATitle }} ↔ {{ ov.sourceBTitle }}（{{ ov.similarity }}%）
              </n-tag>
            </div>
            <p style="font-size:13.5px;color:var(--text-secondary);">{{ cand.angle }}</p>
            <p style="font-size:13px;color:var(--text-muted);">{{ cand.reason }}</p>
            <div v-if="boundTitlesOf(cand).length" style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:2px;">
              <span class="muted-label">绑定资料：</span>
              <n-tag v-for="t in boundTitlesOf(cand)" :key="t" size="small" round :bordered="false">{{ t }}</n-tag>
            </div>
          </div>
        </div>

        <div class="ios-header-row">
          <span id="ai-plan-selected-count" class="muted-label">
            {{ wb.l(`已选 ${selectedCount} 个选题`, `${selectedCount} selected`) }}
          </span>
          <n-button id="ai-plan-confirm" type="primary" size="small" :disabled="wb.busy.value || selectedCount === 0" @click="confirmAdopt">
            {{ wb.l('确认采纳', 'Adopt Selected') }}
          </n-button>
        </div>
        <p v-if="adoptError" id="ai-plan-error" class="form-error" role="alert">{{ adoptError }}</p>
      </div>

      <!-- 知识库缺口引导卡片 -->
      <div v-if="gap" id="ai-plan-gap-panel" class="ios-inset-panel gap-card" role="region" aria-label="知识库资料缺口引导">
        <div class="ios-header-row">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <n-tag id="ai-plan-gap-badge" type="info" size="small" round>{{ gapBadgeText }}</n-tag>
            <strong id="ai-plan-gap-title">{{ gapTitleText }}</strong>
          </div>
          <n-button id="ai-plan-gap-close" quaternary size="small" @click="gap = null">收起</n-button>
        </div>

        <p id="ai-plan-gap-reason" style="font-size:14px;color:var(--text-primary);line-height:1.65;">{{ gap.reason || '请先在知识库补充相关资料后重试。' }}</p>

        <div v-if="gap.missing?.length" id="ai-plan-gap-missing" style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
          <span class="muted-label" style="font-weight:500;">建议补充：</span>
          <n-tag v-for="m in gap.missing" :key="m" size="small" round>{{ m }}</n-tag>
        </div>

        <div v-if="themeTags.length" id="ai-plan-gap-themes" style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
          <span class="muted-label" style="font-weight:500;">{{ gap.closestSources?.length ? '最接近的现有资料：' : '当前库内已有方向：' }}</span>
          <n-tag v-for="t in themeTags" :key="t" size="small" round :bordered="false">{{ t }}</n-tag>
        </div>

        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <n-button id="ai-plan-gap-add-source" type="primary" size="small" :disabled="wb.busy.value" @click="goAddSourceFromGap">
            + 去知识库补充资料
          </n-button>
          <n-button
            v-if="gap.gapType === 'all_sources_used'"
            id="ai-plan-gap-allow-reuse"
            secondary
            size="small"
            :disabled="wb.busy.value || wb.aiTask.active"
            @click="allowReuseAndRetry"
          >
            关闭限制并复用旧资料
          </n-button>
          <n-button
            v-if="gap.gapType === 'weak_evidence'"
            id="ai-plan-gap-weak-proceed"
            type="warning"
            secondary
            size="small"
            :disabled="wb.busy.value || wb.aiTask.active"
            @click="() => triggerAiPlan({ allowWeakEvidence: true })"
          >
            按弱依据继续规划
          </n-button>
          <n-button v-if="gap.focus" id="ai-plan-gap-clear-focus" secondary size="small" :disabled="wb.busy.value" @click="clearFocusAndRetry">
            清空方向，按现有全库出题
          </n-button>
        </div>
      </div>

      <!-- 状态筛选条 -->
      <div id="status-filters" style="display:flex;flex-wrap:wrap;gap:8px;" role="group" aria-label="按内容状态筛选">
        <button
          v-for="tab in filterTabs"
          :key="tab.value"
          type="button"
          class="filter-pill-btn"
          :class="{ active: filter === tab.value }"
          :disabled="wb.busy.value"
          @click="filter = tab.value"
        >
          <span>{{ tab.label }}</span>
          <span style="opacity:0.75;">{{ tab.count }}</span>
        </button>
      </div>

      <!-- 内容列表 -->
      <div id="content-list" class="ios-list" :aria-label="wb.l('内容任务队列', 'Topic queue')">
        <div v-if="!visibleItems.length" style="padding:36px 16px;text-align:center;">
          <n-empty :description="pendingItems.length ? wb.l('当前筛选下没有选题', 'No topics match this filter') : wb.l('暂无待写选题', 'No topics in queue yet')">
            <template #extra>
              <n-button size="small" secondary @click="pendingItems.length ? (filter = 'all') : wb.navigate('idea')">
                {{ pendingItems.length ? wb.l('查看全部', 'Show All') : wb.l('先评估一个新想法', 'Evaluate a New Idea') }}
              </n-button>
            </template>
          </n-empty>
        </div>

        <div
          v-for="item in visibleItems"
          :key="item.id"
          class="ios-row list-row is-clickable"
          role="button"
          tabindex="0"
          @click="onRowClick($event, item.id)"
          @keydown.enter.prevent="wb.openItem(item.id)"
          @keydown.space.prevent="wb.openItem(item.id)"
        >
          <div class="ios-row-main">
            <div class="ios-row-title">{{ item.title }}</div>
            <div v-if="item.angle" class="ios-row-desc">{{ item.angle }}</div>
          </div>
          <div class="ios-row-meta">
            <span>{{ wb.l(`第 ${formatNumber(item.revision)} 版`, `Rev ${formatNumber(item.revision)}`) }}</span>
            <n-tag size="small" round :type="statusType(item.status)" :bordered="false">{{ wb.statusLabel(item.status) }}</n-tag>
            <button
              type="button"
              class="icon-btn delete-topic-btn"
              :title="wb.l('删除选题', 'Delete topic')"
              :aria-label="wb.l(`删除选题：${item.title}`, `Delete topic: ${item.title}`)"
              :disabled="wb.busy.value"
              @click.stop="deleteTopic(item)"
            >
              <AppIcon name="trash" />
            </button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { NTabs, NTab, NInput, NButton, NTag, NEmpty, NSelect, NSwitch } from 'naive-ui';
import AppIcon from '../components/AppIcon.vue';
import ModelSelector from '../components/ModelSelector.vue';
import AiThinkingCard from '../components/AiThinkingCard.vue';
import EvidenceBadge from '../components/EvidenceBadge.vue';
import { STATUS_META } from '../theme.js';
import { formatNumber, sortNewest } from '../composables/useWorkbench.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const focusInput = ref('');
const planCount = ref(3);
const unusedOnly = ref(typeof window !== 'undefined' && window.localStorage?.getItem('workbench_plan_unused_only') === '1');
watch(unusedOnly, val => {
  try { window.localStorage?.setItem('workbench_plan_unused_only', val ? '1' : '0'); } catch {}
});
const planCountOptions = computed(() => [1, 2, 3, 4, 5].map(n => ({
  label: props.wb.l(`${n} 条`, `${n} topics`),
  value: n,
})));
const planError = ref('');

const manualOpen = ref(false);
const manualTitle = ref('');
const manualAngle = ref('');
const manualSourceIds = ref([]);
const manualError = ref('');

const sourceSelectOptions = computed(() => {
  const all = props.wb.state.value?.sources || [];
  return all.map(s => ({
    label: s.kind === 'builtin' ? `${s.title}（内置）` : s.title,
    value: s.id,
  }));
});

const candidates = ref([]);
const planSummary = ref('');
const adoptError = ref('');
const overlapReport = ref(null);
const overlapExpanded = ref(false);
const gap = ref(null);

const filter = ref('all');

const pendingItems = computed(() => {
  const items = props.wb.state.value?.items || [];
  return sortNewest(items).filter(item => !item.archived && item.status !== 'published');
});

const filterTabs = computed(() => {
  const defs = [
    ['all', props.wb.l('全部', 'All')],
    ['idea', props.wb.l('待起草', 'To Draft')],
    ['draft', props.wb.l('草稿', 'Draft')],
    ['reviewed', props.wb.l('已检查', 'Checked')],
    ['approved', props.wb.l('待发布', 'Ready')],
  ];
  return defs.map(([value, label]) => ({
    value,
    label,
    count: value === 'all' ? pendingItems.value.length : pendingItems.value.filter(i => i.status === value).length,
  }));
});

const visibleItems = computed(() => pendingItems.value.filter(i => filter.value === 'all' || i.status === filter.value));
const selectedCount = computed(() => candidates.value.filter(c => c.checked).length);
const hasOverlapNotice = computed(() => {
  const rep = overlapReport.value;
  return Boolean(rep && ((rep.sourceOverlaps?.length || 0) > 0 || (rep.coveredAvoided?.length || 0) > 0));
});
const overlapBadgeText = computed(() => {
  const rep = overlapReport.value;
  if (!rep) return '';
  const parts = [];
  if (rep.sourceOverlaps?.length) parts.push(`${rep.sourceOverlaps.length} 处资料重叠`);
  if (rep.coveredAvoided?.length) parts.push(`${rep.coveredAvoided.length} 条历史避重`);
  return parts.join(' · ') || '重叠检测提醒';
});
const overlapSummaryText = computed(() => {
  const rep = overlapReport.value;
  if (!rep) return '';
  return rep.hasDuplicateCandidates
    ? '已尽量避开已写/已发内容，仍有一部分候选与旧作重叠（已自动取消默认勾选）'
    : '出题前已对交叉资料去重，并优先为您避开已写/已发内容';
});

const gapBadgeText = computed(() => {
  const g = gap.value;
  if (!g) return '';
  if (g.gapType === 'empty_library') return '知识库暂无资料';
  if (g.gapType === 'all_sources_used') return `全部 ${formatNumber(g.searchedCount || 0)} 份资料均已使用 · 未消耗模型额度`;
  if (g.gapType === 'no_local_match') return `已查 ${formatNumber(g.searchedCount || 0)} 份资料 · 0 份命中 · 未消耗模型额度`;
  if (g.gapType === 'weak_evidence') return `弱依据 · 已查 ${formatNumber(g.searchedCount || 0)} 份资料 · 未消耗模型额度`;
  return `已查 ${formatNumber(g.searchedCount || 0)} 份资料 · 匹配 ${formatNumber(g.matchedCount || 0)} 份（依据不足）`;
});

const gapTitleText = computed(() => {
  const g = gap.value;
  if (!g) return '';
  if (g.gapType === 'all_sources_used') return '当前没有未写过的新资料';
  if (!g.focus) return '当前知识库资料尚不足以规划新选题';
  if (g.gapType === 'weak_evidence') return `与「${g.focus}」相关的资料依据偏弱`;
  return g.gapType === 'no_local_match'
    ? `当前知识库暂未收录与「${g.focus}」直接相关的内容`
    : `现有资料中与「${g.focus}」相关的依据不足以出题`;
});

const themeTags = computed(() => {
  const g = gap.value;
  if (!g) return [];
  if (Array.isArray(g.closestSources) && g.closestSources.length) {
    return g.closestSources.map(s => s?.title).filter(Boolean);
  }
  return Array.isArray(g.existingThemes) ? g.existingThemes.filter(Boolean) : [];
});

function statusLabel(status) {
  return (STATUS_META[status] || STATUS_META.idea).label;
}

function statusType(status) {
  return (STATUS_META[status] || STATUS_META.idea).type;
}

function boundTitlesOf(cand) {
  const sources = props.wb.state.value?.sources || [];
  return (cand.sourceIds || []).map(sid => sources.find(s => s.id === sid)?.title).filter(Boolean);
}

function toggleManualPanel() {
  if (props.wb.busy.value) return;
  manualOpen.value = !manualOpen.value;
  if (manualOpen.value) {
    manualError.value = '';
    window.setTimeout(() => document.getElementById('manual-topic-title')?.focus(), 0);
  }
}

function closeManualPanel() {
  manualOpen.value = false;
  manualError.value = '';
}

function submitManualTopic() {
  const title = manualTitle.value.trim();
  const angle = manualAngle.value.trim() || '围绕个人定位与知识库资料展开撰写。';
  const existing = new Set((props.wb.state.value?.items || []).map(i => i.id));
  props.wb.runAction(manualError, async () => {
    if (!title) throw new Error('请填写选题标题。');
    await props.wb.writeState('/api/plan', 'POST', {
      items: [{ title, angle, reason: '创作者手动添加的选题', sourceIds: manualSourceIds.value.slice(0, 10) }],
    }, { editorRefresh: true });
    manualTitle.value = '';
    manualAngle.value = '';
    manualSourceIds.value = [];
    manualOpen.value = false;
    const created = (props.wb.state.value?.items || []).filter(i => !existing.has(i.id));
    if (created.length) {
      props.wb.studioDismissed.value = false;
      props.wb.selectedId.value = created[0].id;
      filter.value = 'all';
      props.wb.syncEditorFromCurrent(true);
    }
    props.wb.showToast('已加入待写队列');
  });
}

function triggerAiPlan({ allowWeakEvidence = false } = {}) {
  const count = Number(planCount.value) || 3;
  const focus = focusInput.value.trim();
  props.wb.runAiTask({
    page: 'planning',
    label: '生成选题建议',
    steps: ['扫描知识库资料与历史已发覆盖度', '匹配聚焦方向并过滤撞车题目', '生成可直接开写的新选题建议'],
    errorRef: planError,
    task: async () => {
      gap.value = null;
      try {
        const res = await props.wb.request('/api/plan/ai-suggest', {
          method: 'POST',
          body: {
            count,
            focus,
            ...(allowWeakEvidence ? { allowWeakEvidence: true } : {}),
            ...(unusedOnly.value ? { unusedOnly: true } : {}),
          },
        });
        planSummary.value = res.reason || '智能体推荐选题';
        overlapReport.value = res.overlapReport || null;
        overlapExpanded.value = false;
        candidates.value = (res.candidates || []).map(c => ({ ...c, checked: !c.overlapInfo?.duplicateRisk }));
        adoptError.value = '';
        if (overlapReport.value?.hasDuplicateCandidates) {
          props.wb.showToast(`已生成 ${candidates.value.length} 个建议；疑似撞车项已默认取消勾选`);
        } else if (hasOverlapNotice.value) {
          props.wb.showToast(`已生成 ${candidates.value.length} 个建议；已自动提示资料重叠与避重`);
        } else {
          props.wb.showToast(`已生成 ${candidates.value.length} 个建议选题`);
        }
      } catch (error) {
        if ((error?.code === 'needs_materials' || error?.code === 'weak_evidence') && error.data?.gap) {
          candidates.value = [];
          overlapReport.value = null;
          gap.value = error.data.gap;
          return;
        }
        throw error;
      }
    },
  });
}

function closeCandidates() {
  candidates.value = [];
  overlapReport.value = null;
  overlapExpanded.value = false;
  adoptError.value = '';
}

function confirmAdopt() {
  const chosen = candidates.value
    .filter(c => c.checked)
    .map(({ title, angle, reason, sourceIds }) => ({ title, angle, reason, sourceIds }));
  if (!chosen.length) return;
  const existing = new Set((props.wb.state.value?.items || []).map(i => i.id));
  props.wb.runAction(adoptError, async () => {
    await props.wb.writeState('/api/plan', 'POST', { items: chosen }, { editorRefresh: true });
    candidates.value = [];
    overlapReport.value = null;
    overlapExpanded.value = false;
    const created = (props.wb.state.value?.items || []).filter(i => !existing.has(i.id));
    if (created.length) {
      props.wb.studioDismissed.value = false;
      props.wb.selectedId.value = created[0].id;
      filter.value = 'all';
      props.wb.syncEditorFromCurrent(true);
    }
    props.wb.showToast(`已采纳 ${created.length} 个选题`);
  });
}

function goAddSourceFromGap() {
  if (props.wb.busy.value) return;
  const gFocus = gap.value?.focus || focusInput.value.trim();
  gap.value = null;
  props.wb.sourcePrefillTitle.value = gFocus ? gFocus.slice(0, 200) : '';
  props.wb.sourceTab.value = 'text';
  props.wb.navigate('sources', { focus: false });
}

function clearFocusAndRetry() {
  if (props.wb.busy.value) return;
  focusInput.value = '';
  gap.value = null;
  triggerAiPlan();
}

function allowReuseAndRetry() {
  if (props.wb.busy.value) return;
  unusedOnly.value = false;
  gap.value = null;
  triggerAiPlan();
}

function onRowClick(event, id) {
  if (event.target.closest('button')) return;
  props.wb.openItem(id);
}

async function deleteTopic(item) {
  if (props.wb.busy.value || item.status === 'published') return;
  const ok = await props.wb.confirmAction({
    title: '删除选题',
    content: `确定删除选题「${item.title}」吗？删除后不可恢复。`,
    positiveText: '确认删除',
    type: 'error',
  });
  if (!ok) return;
  props.wb.runAction(planError, async () => {
    await props.wb.writeState(`/api/items/${encodeURIComponent(item.id)}`, 'DELETE', {}, { editorRefresh: true });
    if (props.wb.selectedId.value === item.id) {
      props.wb.selectedId.value = null;
      props.wb.syncEditorFromCurrent(true);
    }
    props.wb.showToast('已删除选题');
  });
}
</script>

<style scoped>
.ai-suggest-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.ai-suggest-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
  flex-shrink: 0;
  max-width: 100%;
  min-width: 0;
}
.plan-unused-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--text-secondary); cursor: pointer; user-select: none; white-space: nowrap; padding-right: 4px; }
@media (max-width: 720px) {
  .ai-suggest-controls { flex-wrap: wrap; flex-shrink: 1; width: 100%; }
}

.ios-checkbox {
  width: 17px;
  height: 17px;
  accent-color: var(--accent);
  cursor: pointer;
}

.filter-pill-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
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

.filter-pill-btn:hover {
  background: var(--bg-surface-hover);
}

.filter-pill-btn.active {
  background: var(--bg-active-subtle);
  color: var(--text-primary);
  border-color: transparent;
}

.overlap-banner {
  background: var(--warn-bg);
  border: 1px solid var(--warn-border);
  border-radius: 12px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.overlap-detail-line {
  font-size: 12.5px;
  color: var(--text-secondary);
  line-height: 1.55;
}

.candidate-card.has-duplicate-risk {
  border-color: var(--err-border);
  background: var(--err-bg);
}
</style>
