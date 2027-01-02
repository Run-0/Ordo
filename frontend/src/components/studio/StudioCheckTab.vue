<template>
  <div id="studio-tab-check" style="display:flex;flex-direction:column;gap:14px;">
    <div style="display:flex;flex-direction:column;gap:8px;">
      <strong style="font-size:13.5px;color:var(--text-secondary);">关联资料（<span id="reference-count">{{ linkedSources.length }}</span>）</strong>
      <div id="editor-sources" style="display:flex;flex-direction:column;gap:6px;">
        <p v-if="!linkedSources.length" class="muted-label">暂无关联资料，可前往「知识库」补充。</p>
        <div v-for="refEntry in linkedSources" :key="refEntry.id" class="ios-row" style="padding:8px 12px;">
          <div style="display:flex;align-items:center;gap:8px;">
            <AppIcon name="book" />
            <a v-if="refEntry.url" :href="refEntry.url" class="muted-link" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{{ refEntry.title }}</a>
            <span v-else>{{ refEntry.title }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="ios-inset-panel" style="gap:10px;padding:12px 14px;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <n-button
          id="review-draft"
          secondary
          size="small"
          :loading="isVerifying"
          :disabled="wb.busy.value || wb.aiTask.active || isPublished || !validText"
          @click="runReview"
        >
          {{ isVerifying
            ? wb.l(`核查中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Checking (${wb.formatElapsed(wb.aiTask.elapsedSec)})`)
            : wb.l('运行发布前检查', 'Run Pre-Publish Check') }}
        </n-button>
        <label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;">
          <input
            id="ai-verify-toggle"
            v-model="aiVerifyChecked"
            type="checkbox"
            class="ios-checkbox"
            :disabled="wb.busy.value || isPublished || !validText || !aiCanClick"
          />
          <span style="font-size:13px;color:var(--text-secondary);">{{ wb.l('附加 AI 对照资料核查', 'Also run AI fact-check against sources') }}</span>
        </label>
      </div>
    </div>

    <AiThinkingCard
      v-if="isVerifying"
      :label="wb.aiTask.label"
      :steps="wb.aiTask.steps"
      :elapsed-sec="wb.aiTask.elapsedSec"
      :cancelling="wb.aiTask.cancelling"
      compact
      @cancel="wb.cancelActiveAiTask()"
    />

    <div id="review-results">
      <p v-if="!item?.review" class="muted-label">点击上方「运行发布前检查」，通过后即可送入待发布。</p>
      <div v-else class="check-list review-compact-wrap">
        <div class="review-summary-bar" :class="reviewBlockers.length ? 'is-blocked' : 'is-passed'">
          <div class="review-summary-main">
            <span class="review-status-dot" aria-hidden="true"></span>
            <strong>
              {{ reviewBlockers.length ? `需先修复 ${reviewBlockers.length} 项必改问题` : '检查已通过，可确认进入待发布' }}
            </strong>
            <span v-if="reviewDetails.length" class="review-summary-meta">
              · {{ reviewDetails.length }} 条明细
            </span>
          </div>
          <n-button
            v-if="reviewDetails.length"
            id="toggle-review-details-btn"
            quaternary
            size="tiny"
            @click="reviewDetailsOpen = !reviewDetailsOpen"
          >
            {{ reviewDetailsOpen ? '收起明细' : '查看明细' }}
          </n-button>
        </div>

        <ul v-if="reviewBlockers.length" class="review-detail-list is-blocker-list">
          <li v-for="(chk, idx) in reviewBlockers" :key="`b-${idx}`" class="review-detail-row blocker">
            <span class="review-detail-dot" aria-hidden="true"></span>
            <span>{{ chk.message }}</span>
          </li>
        </ul>

        <ul v-if="reviewDetailsOpen && reviewDetails.length" id="review-details-list" class="review-detail-list">
          <li v-for="(chk, idx) in reviewDetails" :key="`d-${idx}`" class="review-detail-row" :class="chk.level">
            <span class="review-detail-dot" aria-hidden="true"></span>
            <span>{{ chk.message }}</span>
          </li>
        </ul>

        <p class="review-footnote">
          发布前请人工复核核心事实与步骤。
        </p>
      </div>
    </div>

    <form v-if="!isPublished" id="approve-form" class="ios-inset-panel" style="gap:12px;" @submit.prevent="submitApprove">
      <label style="display:flex;align-items:center;gap:10px;cursor:pointer;">
        <input
          id="human-confirm"
          v-model="humanConfirmed"
          type="checkbox"
          class="ios-checkbox"
          :disabled="wb.busy.value || !reviewed || blocked || isPublished"
        />
        <span style="font-size:14px;">{{ wb.l('我已人工核对正文与引用内容无误，允许进入待发布', 'I have manually verified the draft and citations and approve it for publishing') }}</span>
      </label>
      <div style="display:flex;gap:10px;flex-wrap:wrap;">
        <n-button
          id="approve-draft"
          attr-type="submit"
          type="primary"
          size="small"
          :disabled="wb.busy.value || isPublished || wb.editorDirty.value || !reviewed || blocked || !humanConfirmed"
        >
          {{ wb.l('确认进入待发布', 'Approve for Publishing') }}
        </n-button>
        <n-button v-if="item?.status === 'approved'" id="go-publish-btn" secondary size="small" data-go="publish" @click="wb.navigate('publish')">
          {{ wb.l('前往发布管理', 'Go to Publishing') }}
        </n-button>
      </div>
      <p v-if="approveError" id="approve-error" class="form-error" role="alert">{{ approveError }}</p>
      <p id="approve-hint" class="muted-label">{{ approveHint }}</p>
    </form>

    <div v-if="isPublished" id="published-info" class="ios-inset-panel" style="gap:6px;">
      <span class="muted-label">{{ item?.externalRecord ? '已发布（平台表导入）' : '已手工标记发布' }}</span>
      <p class="muted-label">发布时间：{{ formatDate(item?.publishedAt) }}</p>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { NButton } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import AiThinkingCard from '../AiThinkingCard.vue';
import { formatDate, safeUrl } from '../../composables/workbench/workbenchFormatters.js';

const props = defineProps({
  wb: { type: Object, required: true },
  item: { type: Object, default: null },
  isPublished: { type: Boolean, default: false },
  validText: { type: Boolean, default: false },
  aiCanClick: { type: Boolean, default: false },
});

const aiVerifyChecked = ref(props.wb.prefs.defaultAiVerify);
const humanConfirmed = ref(false);
const approveError = ref('');
const reviewDetailsOpen = ref(false);

const isVerifying = computed(() => (
  props.wb.aiTask.active && props.wb.aiTask.page === 'studio' && props.wb.aiTask.subTask === 'verify'
));

const linkedSources = computed(() => {
  const sids = Array.isArray(props.item?.sourceIds) ? props.item.sourceIds : [];
  const all = props.wb.state.value?.sources || [];
  return sids.map(sid => {
    const src = all.find(s => s.id === sid);
    if (!src) return { id: sid, title: `资料不可用：${sid}`, url: null };
    return { id: sid, title: src.title, url: safeUrl(src.url) };
  });
});

const checks = computed(() => props.item?.review?.checks || []);
const reviewBlockers = computed(() => checks.value.filter(c => c.level === 'blocker'));
const reviewDetails = computed(() => {
  const redundantBoilerplate = [
    /^AI 草稿尚未经过事实核查/,
    /^本次检查只运行本地文字规则/,
  ];
  const seen = new Set();
  const out = [];
  for (const chk of checks.value) {
    if (chk.level === 'blocker') continue;
    const raw = String(chk.message || '').trim();
    if (!raw || redundantBoilerplate.some(re => re.test(raw))) continue;
    const clean = raw.replace(/；不代表事实、版权或平台审核通过。?$/, '');
    if (seen.has(clean)) continue;
    seen.add(clean);
    out.push({ level: chk.level, message: clean });
  }
  return out;
});

const reviewed = computed(() => Boolean(props.item?.review && props.item.review.revision === props.item.revision && !props.wb.editorDirty.value));
const blocked = computed(() => reviewBlockers.value.length > 0);

const approveHint = computed(() => {
  if (props.isPublished) return '已发布';
  if (props.wb.editorDirty.value) return '正文有修改，请先回「编辑正文」保存再检查。';
  if (!reviewed.value) return '请先运行发布前检查。';
  if (blocked.value) return '存在待修复项，请修改正文后重新检查。';
  if (props.item?.status === 'approved') return '已确认，可前往发布管理。';
  return '勾选核实声明后即可确认进入待发布。';
});

watch([() => props.item?.id, () => props.item?.revision], () => {
  humanConfirmed.value = false;
  approveError.value = '';
  reviewDetailsOpen.value = false;
});

watch([() => props.aiCanClick, () => props.validText, () => props.isPublished], () => {
  if (props.isPublished || !props.validText || !props.aiCanClick) {
    aiVerifyChecked.value = props.wb.prefs.defaultAiVerify;
  }
});

async function runReview() {
  const cur = props.item;
  if (!cur || props.wb.busy.value || props.wb.aiTask.active) return;
  const wantAi = Boolean(aiVerifyChecked.value && props.aiCanClick && props.validText);
  if (!wantAi) {
    props.wb.runAction(approveError, async () => {
      await props.wb.saveEditorIfDirty();
      await props.wb.writeState(
        `/api/items/${encodeURIComponent(cur.id)}/review`,
        'POST',
        {},
        { editorRefresh: true },
      );
      props.wb.showToast('发布前检查已完成');
    });
    return;
  }

  approveError.value = '';
  try {
    await props.wb.saveEditorIfDirty();
    const latest = await props.wb.loadConnectionStatus();
    if (!latest || !props.wb.connectionView.value?.canGenerateDraft) {
      throw new Error(`${props.wb.connectionView.value?.reason || 'AI 暂不可用'} 未发起 AI 核查，请取消勾选或先解决连接问题。`);
    }
    const okVerify = await props.wb.confirmAction({
      title: '发起 AI 对照核查',
      content: '将把当前正文与知识库资料发给 AI 进行一致性对照核查（受单次请求长度与安全护栏保护），继续吗？',
      positiveText: '开始核查',
      type: 'primary',
    });
    if (!okVerify) return;
    await props.wb.runAiTask({
      page: 'studio',
      subTask: 'verify',
      label: 'AI 对照核查',
      steps: ['先过本地规则与格式阻断检查', '提取正文结论与知识库逐条对比', '合并写入发布前检查清单'],
      errorRef: approveError,
      task: async () => {
        await props.wb.writeState(
          `/api/items/${encodeURIComponent(cur.id)}/review`,
          'POST',
          { aiVerify: true },
          { editorRefresh: true },
        );
        props.wb.showToast('本地检查与 AI 对照核查已完成');
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : '发布前检查未能完成。';
    approveError.value = message;
    props.wb.showToast(message, true);
  }
}

function submitApprove() {
  const cur = props.item;
  if (!cur || props.wb.busy.value) return;
  props.wb.runAction(approveError, async () => {
    if (props.wb.editorDirty.value) throw new Error('正文有未保存修改，请先保存。');
    if (!humanConfirmed.value) throw new Error('请先勾选确认声明。');
    props.wb.allowApprovedView.value = true;
    await props.wb.writeState(`/api/items/${encodeURIComponent(cur.id)}/approve`, 'POST', {}, { editorRefresh: true });
    props.wb.showToast('已确认进入待发布');
  });
}
</script>

<style scoped>
.ios-checkbox {
  width: 17px;
  height: 17px;
  accent-color: var(--accent);
  cursor: pointer;
  flex-shrink: 0;
}

.review-compact-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.review-summary-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 13.5px;
}

.review-summary-bar.is-passed { background: var(--ok-bg); color: var(--ok-text); }
.review-summary-bar.is-blocked { background: var(--err-bg); color: var(--err-text); }
.review-summary-main { display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.review-status-dot { width: 8px; height: 8px; border-radius: 999px; background: currentColor; flex-shrink: 0; }
.review-summary-meta { font-size: 12.5px; opacity: 0.78; }
.review-detail-list { list-style: none; margin: 0; padding: 8px 12px; border-radius: 10px; background: var(--bg-inset); border: 1px solid var(--border-subtle); display: flex; flex-direction: column; gap: 6px; }
.review-detail-list.is-blocker-list { background: var(--err-bg); border-color: var(--err-border); }
.review-detail-row { display: flex; align-items: flex-start; gap: 8px; font-size: 13px; line-height: 1.55; color: var(--text-secondary); }
.review-detail-row.blocker { color: var(--err-text); font-weight: 500; }
.review-detail-dot { width: 6px; height: 6px; border-radius: 999px; margin-top: 7px; flex-shrink: 0; background: var(--text-muted); }
.review-detail-row.pass .review-detail-dot { background: var(--ok-border); }
.review-detail-row.warning .review-detail-dot { background: var(--warn-border); }
.review-detail-row.blocker .review-detail-dot { background: var(--err-border); }
.review-footnote { margin: 0; font-size: 12px; color: var(--text-muted); }
</style>
